"""Renúncia ao prazo no eproc, expressamente solicitada pelo usuário.

O eproc não tem um botão próprio: a renúncia é o evento "Renúncia ao Prazo" do formulário Movimentar/Peticionar,
lançado sem documentos e com os prazos marcados. Um pedido encerra de uma vez todos os prazos do processo que estão
na lista do Painel do Advogado (o formulário aceita vários). A intimação ainda pendente tem o prazo aberto antes
("Abrir Prazo"), como no protocolo da petição; se o eproc não deixar abrir (DJEN), a renúncia vai pelo evento
"Ciência, com Renúncia ao Prazo", desde que o formulário mostre o prazo da intimação.

O registro fica em protocolos_eproc (renuncia=1): o histórico, a conferência do resultado incerto e a saída da lista
na hora são os mesmos da petição protocolada. Vale para análises concluídas, com ou sem peça.
"""
import json
import shutil
import traceback

from pydantic import BaseModel, ConfigDict

from . import db, sistemas
from . import eproc
from . import eproc_portal as portal
from .config import ORIGENS_2G, eh_eproc

Erro = eproc.Erro
ANALISE_CONCLUIDA = ("concluido", "sem_peca")
EVENTO = "RENÚNCIA AO PRAZO"      # nome provisório; o executor grava o nome exato oferecido pelo eproc


class Pedido(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    confirmar: bool
    versao: int
    assinatura: str
    confirmar_pendencia_cliente: bool = False


def motivo(r, incerto=False):
    """Motivo que impede a renúncia agora; None se nada impede. `r` é a linha do processo com o protocolo atual
    (estado_protocolo) e, quando conhecido, se há protocolo incerto no histórico. Um dicionário."""
    if not eh_eproc(r["sistema"]) or r["sistema"] in ORIGENS_2G:
        return "A renúncia está disponível para intimações do eproc de primeiro grau."
    if incerto:
        return eproc.INCERTO
    if r["status"] not in ANALISE_CONCLUIDA:
        return "A renúncia exige uma análise concluída."
    if not r["presente"]:
        return "O processo saiu da lista do eproc. Atualize as intimações."
    if not r["versao"] or not r["assinatura"] or r["assinatura_gerada"] != r["assinatura"]:
        return "A intimação mudou desde a análise. Colete e analise novamente."
    # Na lista e na página: estado_protocolo; na consulta do eproc.py: protocolo_estado.
    if r.get("estado_protocolo", r.get("protocolo_estado")) not in (None, "falhou"):
        return "Já existe protocolo ou renúncia registrado ou em andamento para esta intimação."
    if not (db.json_carregar(r["dados"], {}) or {}).get("intimacoes"):
        return "A coleta não identificou as intimações do processo."
    return None


def resumo(r):
    """Situação da renúncia para a lista e a página do processo."""
    m = motivo(r, bool(r.get("protocolo_incerto")))
    return {"renuncia_eproc": {"pode": m is None, "motivo": m or "", "atual": bool(r.get("renuncia_eproc_atual"))}}


def _pedido(p, usuario):
    from . import pipeline
    if not p:
        raise Erro("Processo não encontrado.")
    m = motivo(p, bool(p["incerto"]))
    if m:
        raise Erro(m)
    if p["bloqueado_por"] not in (None, usuario["id"]):
        raise Erro("Outro usuário está trabalhando neste processo.")
    try:
        if not pipeline.coleta_confere(p):
            raise Erro("A coleta utilizada na análise diverge das intimações atuais. Colete e analise novamente.")
        prazos = eproc._prazos(p)
    except (OSError, ValueError):
        raise Erro("Não foi possível conferir a coleta desta análise.") from None
    if not prazos or any(a["seq"] is None for a in prazos):
        raise Erro("Os autos coletados não identificam o evento de cada prazo. Colete os autos novamente.")
    res = pipeline.normalizar_resultado(db.json_carregar(p["resultado"], {}))
    tem_peca = p["status"] == "concluido"
    return {"id": p["id"], "numero": p["numero"], "assinatura": p["assinatura"], "versao": p["versao"],
            "prazos": prazos, "abrir": any(a["pendente"] for a in prazos), "tem_peca": tem_peca,
            "depende_do_cliente": res.get("depende_do_cliente") is True,
            "conferir_cliente": res.get("depende_do_cliente") is True or (
                not tem_peca and res.get("depende_do_cliente") is not False),
            "justificativa": "" if tem_peca else res.get("motivo_sem_peca") or res.get("providencia") or ""}


def previa(pid, usuario):
    p = db.um(eproc.CONSULTA, (pid,))
    try:
        return _pedido(p, usuario)
    except Erro as e:
        return {"id": pid, "numero": p["numero"] if p else None, "motivo": str(e)}


def iniciar(pid, pedido, usuario):
    if pedido.confirmar is not True:
        raise Erro("Confirme a renúncia ao prazo.")
    anterior = None
    with db.conexao() as con:
        con.execute("BEGIN IMMEDIATE")
        p = con.execute(eproc.CONSULTA, (pid,)).fetchone()
        p = dict(p) if p else None
        atual = _pedido(p, usuario)
        if (pedido.versao, pedido.assinatura) != (atual["versao"], atual["assinatura"]):
            raise Erro("A análise ou as intimações mudaram. Abra novamente a confirmação.")
        if atual["conferir_cliente"] and pedido.confirmar_pendencia_cliente is not True:
            raise Erro("Confira a pendência do cliente e confirme que pode renunciar a este prazo.")
        antigo = con.execute("SELECT pasta FROM protocolos_eproc WHERE processo_id=? AND assinatura=?",
                             (pid, p["assinatura"])).fetchone()
        anterior = antigo["pasta"] if antigo else None
        agora = db.agora()
        msg = "Aguardando o navegador para renunciar ao prazo no eproc."
        prot = con.execute("""INSERT INTO protocolos_eproc(processo_id,assinatura,versao,usuario_id,evento,prazos,
            documentos,pasta,estado,mensagem,atualizado_em,renuncia,status_analise,ciencia)
            VALUES(?,?,?,?,?,?,'[]','','preparando',?,?,1,?,0)
            ON CONFLICT(processo_id,assinatura) DO UPDATE SET versao=excluded.versao,usuario_id=excluded.usuario_id,
            evento=excluded.evento,prazos=excluded.prazos,documentos='[]',pasta='',estado='preparando',
            mensagem=excluded.mensagem,atualizado_em=excluded.atualizado_em,renuncia=1,
            status_analise=excluded.status_analise,ciencia=0,recibo=NULL
            WHERE protocolos_eproc.estado='falhou' RETURNING id""",
            (pid, p["assinatura"], p["versao"], usuario["id"], EVENTO, db.json_texto(atual["prazos"]), msg, agora,
             p["status"])).fetchone()
        if not prot:
            raise Erro("Já existe protocolo ou renúncia registrado ou em andamento para esta intimação.")
        prot = prot["id"]
        con.execute("UPDATE processos SET status='protocolando',mensagem=?,bloqueado_por=?,"
                    "bloqueado_em=COALESCE(bloqueado_em,?),atualizado_em=? WHERE id=?",
                    (msg, usuario["id"], agora, agora, pid))
    if anterior:
        # PDFs de uma petição anterior que falhou nesta mesma intimação.
        shutil.rmtree(eproc.PASTA / anterior, ignore_errors=True)
    try:
        sistemas.navegador(p["sistema"]).agendar("protocolar", prot)
    except Exception:
        eproc._falha(prot, "Não foi possível iniciar o navegador do eproc.")
        raise Erro("Não foi possível iniciar o navegador do eproc.") from None
    return {"ok": True, "id": prot}


def executar(nav, r):
    from . import pipeline
    prot = r["id"]
    def etapa(msg, enviando=False):
        eproc._etapa(prot, msg, enviando)
    try:
        p = pipeline.carregar(r["processo_id"])
        etapa("Localizando o processo nas listas de intimações do eproc.")
        alvo = eproc._abrir_pendentes(nav, prot, p, r["assinatura"], etapa, renuncia=True)
        ciencia = alvo.pop("prazo_nao_aberto", False)     # DJEN: "Ciência, com Renúncia ao Prazo"
        seq, evento = portal.renunciar(nav, alvo, json.loads(r["prazos"]), etapa, ciencia, eproc._diagnostico_pendentes)
        with db.conexao() as con:
            con.execute("UPDATE protocolos_eproc SET evento=? WHERE id=?", (evento, prot))
            atual = con.execute("SELECT * FROM protocolos_eproc WHERE id=? AND estado='enviando'", (prot,)).fetchone()
            if atual:
                eproc._encerrar(con, atual, "cumprido", "Prazo renunciado no eproc.", f"Evento {seq}")
    except (Erro, portal.ErroPortal, sistemas.ErroSistema) as e:
        eproc._falha(prot, str(e)[:500] if "://" not in str(e) else "O eproc não conseguiu concluir a operação.")
    except Exception:
        traceback.print_exc()
        atual = db.um("SELECT mensagem FROM protocolos_eproc WHERE id=?", (prot,))
        eproc._falha(prot, "Falha na renúncia. " + atual["mensagem"])
