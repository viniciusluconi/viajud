"""Consultas ao Projudi e ao eproc pedidas pelo chat de IA (fase 3).

A IA não navega livremente: ela pede, por uma ferramenta, a leitura dos andamentos de um processo, e o servidor põe o
comando "coletar" (sem baixar documentos) na fila do navegador do sistema, a mesma da coleta, abaixo do protocolo e da
renúncia na prioridade. O coletor roda com a guarda da coleta, que bloqueia os endereços de ciência, de protocolo e de
renúncia: a consulta não tem efeito no tribunal. Nada é gravado no processo; o que fica é o registro de cada consulta
(quem, qual processo, quando, resultado).

Limites: um número máximo de consultas por hora por sistema (`chat_consultas_hora`, 30 de início), nada roda com o
login suspenso ou sem cadastro, e cada consulta espera no máximo TEMPO_MAXIMO na fila e no tribunal.

Processo que não está no Viajud: só no eproc, pela pesquisa rápida do cabeçalho (comando "buscar" do coletor). No
Projudi, a consulta abre os processos que vieram da lista de intimações (o endereço deles vem da lista).
"""
import re
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import busca, db, pipeline, sistemas
from .config import NOME_SISTEMA, ORIGENS_2G, SISTEMAS, eh_eproc

TEMPO_MAXIMO = 300                 # segundos de espera por consulta (fila do navegador + tribunal)
LIMITE_HORA_PADRAO = 30
_TRAVA = threading.Lock()


class Erro(Exception):
    pass


def _nome(sistema):
    return NOME_SISTEMA.get(sistema, sistema)


def mascara_cnj(numero):
    d = busca.digitos(numero)
    if len(d) != 20:
        return str(numero or "").strip()
    return f"{d[:7]}-{d[7:9]}.{d[9:13]}.{d[13]}.{d[14:16]}.{d[16:]}"


def _conferir_login(sistema):
    if sistema in ORIGENS_2G:
        raise Erro("A origem de 2º grau está disponível somente para a lista de intimações.")
    if sistema not in SISTEMAS:
        raise Erro("Sistema desconhecido.")
    if not sistemas.configurado(sistema):
        raise Erro(f"O {_nome(sistema)} não tem usuário e senha cadastrados em Configurações.")
    s = sistemas.suspensao(sistema)
    if s:
        raise Erro(f"O login automático do {_nome(sistema)} está parado ({s.get('mensagem')}). Resolva em "
                   "Configurações › Tribunais antes de consultar.")


def limite_hora():
    return db.cfg_int("chat_consultas_hora", LIMITE_HORA_PADRAO, 1, 200)


def _registrar(usuario, conversa_id, r, sistema, numero, tipo):
    """Confere o limite por hora do sistema e registra a consulta (estado na_fila), numa operação só."""
    maximo = limite_hora()
    desde = (datetime.now(timezone.utc) - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S")
    with _TRAVA:
        n = db.um("SELECT COUNT(*) AS n FROM consultas_tribunal WHERE sistema=? AND criado_em>=?", (sistema, desde))["n"]
        if n >= maximo:
            raise Erro(f"O limite de {maximo} consultas por hora ao {_nome(sistema)} foi atingido. Tente de novo mais "
                       "tarde (o limite protege a conta do escritório no tribunal).")
        cid, _ = db.executar("INSERT INTO consultas_tribunal(usuario_id, conversa_id, processo_id, sistema, numero, tipo, "
                             "estado, criado_em) VALUES(?,?,?,?,?,?,?,?)",
                             (usuario["id"], conversa_id, r["id"] if r else None, sistema, numero, tipo, "na_fila",
                              db.agora()))
    return cid


def _concluir(cid, estado, mensagem):
    db.executar("UPDATE consultas_tribunal SET estado=?, mensagem=?, concluido_em=? WHERE id=?",
                (estado, str(mensagem or "")[:600], db.agora(), cid))


def _eventos_guardados(r):
    pasta = Path(r["pasta"]) if r and r.get("pasta") else None
    arq = pasta / "pacote.json" if pasta else None
    if not (arq and arq.is_file()):
        return None, None
    pac = db.json_carregar(arq.read_text(encoding="utf-8", errors="replace"), {}) or {}
    return {e.get("seq") for e in pac.get("eventos") or [] if isinstance(e, dict)}, pac.get("coletado_em")


def _evento(e):
    docs = [str(d) for d in e.get("documentos") or []]
    return {"seq": e.get("seq"), "data": e.get("data") or "", "descricao": str(e.get("descricao") or "")[:500],
            **({"documentos": docs[:8] + ([f"… e mais {len(docs) - 8}"] if len(docs) > 8 else [])} if docs else {})}


def _resultado(pacote, r, sistema, numero):
    eventos = sorted((e for e in pacote.get("eventos") or [] if isinstance(e, dict)), key=lambda e: -(e.get("seq") or 0))
    conhecidos, coletado_em = _eventos_guardados(r)
    novos = [e for e in eventos if e.get("seq") not in conhecidos] if conhecidos is not None else None
    return {
        "numero": numero, "sistema": sistema, "sistema_nome": _nome(sistema),
        "consultado_em": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "processo_no_viajud": {"id": r["id"], "link": f"#processo/{r['id']}/chat"} if r else None,
        "ultima_coleta_dos_autos_no_viajud": coletado_em,
        "eventos_novos_desde_a_ultima_coleta": [_evento(e) for e in novos[:40]] if novos is not None else
        "sem coleta anterior no Viajud para comparar",
        "ultimos_eventos": [_evento(e) for e in eventos[:30]],
        "total_de_eventos": len(eventos),
        "cabecalho": re.sub(r"[ \t]+", " ", str(pacote.get("cabecalho") or ""))[:2500],
        "avisos": [str(a) for a in pacote.get("avisos") or []][:10],
        "observacao": "Consulta somente de leitura, feita agora no tribunal pela conta do escritório. Os documentos não "
                      "foram baixados: para lê-los, use baixar_autos (processo do Viajud) ou peça ao usuário.",
    }


def consultar(usuario, conversa_id, ref, sistema=None, avisar=None):
    """Andamentos atuais do processo no tribunal (sem baixar documentos e sem gravar nada no processo)."""
    r = busca.achar_processo(ref)
    if r:
        sistema, numero = r["sistema"], r["numero"]
        if pipeline._bloqueia_coleta(r):
            raise Erro("Este processo vem de uma fonte de 2º grau que o Viajud só lista; a consulta não está disponível.")
    else:
        numero = mascara_cnj(ref)
        if len(busca.digitos(ref)) != 20:
            raise Erro("Processo não encontrado no Viajud. Informe o número completo no padrão do CNJ "
                       "(0000000-00.0000.0.00.0000) e o sistema.")
        if not sistema:
            raise Erro("O processo não está no Viajud: informe o sistema (por exemplo \"eproc\" ou \"eproc_tjsc\").")
        if not eh_eproc(sistema):
            raise Erro("No Projudi, o chat consulta só os processos que estão no Viajud (vindos da lista de "
                       "intimações). Este número não está.")
    _conferir_login(sistema)
    cid = _registrar(usuario, conversa_id, r, sistema, numero, "consulta")
    nav = sistemas.navegador(sistema)
    if avisar and sistemas.ocupado(sistema):
        avisar(f"Consulta na fila do navegador do {_nome(sistema)} (há outro trabalho em andamento)")
    opcoes = {"somenteIds": [], "maxDocs": 1, "pausaMs": 0}
    try:
        if r:
            dados = db.json_carregar(r.get("dados"), {}) or {}
            processo = {"numero": numero, "url": dados.get("url") or "", "intimacoes": dados.get("intimacoes") or []}
            if pipeline.recurso_projudi_coletavel(r):
                processo["recurso"] = True
            pacote, _ = pipeline._executar_no_processo(nav, sistema, processo, "coletar", opcoes, timeout=TEMPO_MAXIMO)
        else:
            pacote = nav.executar("buscar", numero, opcoes, timeout=TEMPO_MAXIMO)
    except TimeoutError:
        _concluir(cid, "tempo", "Tempo esgotado")
        raise Erro(f"O navegador do {_nome(sistema)} está ocupado com outro trabalho e a consulta não terminou em "
                   f"{TEMPO_MAXIMO // 60} minutos. Tente de novo mais tarde.") from None
    except Exception as e:  # noqa: BLE001 - o motivo volta para a IA, em linguagem simples
        motivo = pipeline.mensagem_amigavel(e)
        _concluir(cid, "erro", motivo)
        raise Erro(f"A consulta ao {_nome(sistema)} não deu certo: {motivo}") from None
    resultado = _resultado(pacote or {}, r, sistema, numero)
    _concluir(cid, "ok", f"{resultado['total_de_eventos']} evento(s)")
    return resultado


def baixar_autos(usuario, conversa_id, ref):
    """Põe o processo do Viajud na fila para baixar os autos (o mesmo "Só baixar os autos" da tela), sem análise."""
    r = busca.achar_processo(ref)
    if not r:
        raise Erro("Processo não encontrado no Viajud.")
    if r["status"] in pipeline.EM_ANDAMENTO:
        raise Erro("O processo já está em andamento no Viajud. Aguarde terminar.")
    if r.get("versao") and r["status"] == "concluido" and r.get("assinatura") == r.get("assinatura_gerada"):
        raise Erro("O processo tem peça pronta para a intimação atual. Baixar os autos de novo a tiraria do protocolo; "
                   "se for mesmo preciso, o usuário pode fazer isso pela página do processo.")
    _conferir_login(r["sistema"])
    rel = pipeline.processar([r["id"]], "coletar", usuario)
    if not rel["enfileirados"]:
        motivo = (f"{rel['bloqueados'][0].get('por', 'outro usuário')} está trabalhando neste processo."
                  if rel["bloqueados"] else (rel["ignorados"][0].get("motivo") if rel["ignorados"] else "recusado"))
        raise Erro(f"Os autos não entraram na fila: {motivo}")
    db.executar("INSERT INTO consultas_tribunal(usuario_id, conversa_id, processo_id, sistema, numero, tipo, estado, "
                "criado_em) VALUES(?,?,?,?,?,?,?,?)",
                (usuario["id"], conversa_id, r["id"], r["sistema"], r["numero"], "autos", "na_fila", db.agora()))
    return {"processo_id": r["id"], "numero": r["numero"], "situacao": "na fila para baixar os autos",
            "link": f"#processo/{r['id']}/autos",
            "observacao": "A coleta roda em segundo plano (alguns minutos). Quando terminar, os documentos ficam na "
                          "aba Autos e podem ser lidos com listar_documentos e ler_documento."}
