"""Fila de intimações: listas, bloqueio por usuário, coleta, análise, cálculo e geração."""
import hashlib
import itertools
import json
import os
import queue
import re
import shutil
import threading
import time
import traceback
from functools import partial
from pathlib import Path
from urllib.parse import urlsplit

from . import (analise, aprendizado, calculo, capa, certificado, db, eproc, eproc_renuncia, exportacao, gerador,
               openai_ia, protocolo, renuncia, sistemas)
from .config import CLAUDE_MD, EM_ANDAMENTO, NOME_SISTEMA, SAIDA, SISTEMAS, TRABALHO, eh_eproc, ORIGENS_2G

FILA_COLETA = {s: queue.Queue() for s in SISTEMAS}
FILA_ANALISE = queue.Queue()
ATUALIZANDO = {s: False for s in SISTEMAS}
# Resultado da última leitura de cada lista (manual, automática ou pedida pela tela): fim (epoch), ok (None = nenhuma
# leitura desde que o servidor subiu) e falhas seguidas. A atualização automática (agenda.py) decide por ele.
LISTA_RESULTADO = {s: {"fim": 0.0, "ok": None, "falhas": 0} for s in SISTEMAS}
# Cada pedido de processamento recebe um número. Um job só vale enquanto for o pedido vigente do processo: se o
# advogado cancelar e pedir de novo, o job antigo que ainda estava na fila é descartado (sem coletar nem analisar duas
# vezes a mesma pasta). O cancelamento vale para o número do pedido, não para o processo.
JOBS = {}
CANCELAR = set()
_PEDIDOS = itertools.count(1)
_TRAVA = threading.Lock()
_INICIADO = False

MODOS = ("gerar", "coletar", "analisar", "ajustar")
RECUSA_POR_FALTA = re.compile(
    r"^(?:(?:não (?:é possível|há como|foi possível)|inviável|sem peça)\b[^.\n]{0,160}?)?"
    r"(?:(?:por|pela|em razão da)\s+)?(?:faltam?|falta de|ausência de|sem|aguardando|aguarda-se|aguardar)"
    r"\s+(?:a |o |os |uma |prévia )?"
    r"(?:document(?:os?|ação)|comprovante|procuração|autorização|anuência|confirmação do cliente|dados essenciais)\b",
    re.I)


# ---------------------------------------------------------------- utilidades
def _j(texto, padrao=None):
    return db.json_carregar(texto, padrao)


def _status(pid, status, mensagem=""):
    db.executar("UPDATE processos SET status=?, mensagem=?, atualizado_em=? WHERE id=?",
                (status, mensagem[:600], db.agora(), pid))


def _mensagem(pid, mensagem):
    db.executar("UPDATE processos SET mensagem=? WHERE id=?", (mensagem[:600], pid))


def carregar(pid):
    return db.um("SELECT * FROM processos WHERE id=?", (pid,))


# A ciência leva a intimação de "Aguardando Ciência" para "Aguardando Cumprimento" (Projudi) ou de "pendente de
# citação/intimação" para "prazo em aberto" (eproc) e preenche o início e o fim do prazo. O ato continua o mesmo: a
# assinatura (e com ela a peça gerada e o protocolo) não muda.
VOLATEIS_PROJUDI = ("inicio_prazo", "final_prazo")
# eproc: além das datas do prazo, saem a situação e o que só a lista de pendentes mostra (ex.: prazo em dias).
VOLATEIS_EPROC = ("inicio_prazo", "final_prazo", "situacao", "prazo", "ultimo_dia_ciencia")


def estavel(intimacao, sistema=None):
    """A intimação sem o que muda com a ciência. No Projudi, só as que trazem `situacao` (as gravadas antes dela, todas
    aguardando ciência, têm início e fim do prazo vazios). No eproc, todas: as assinaturas antigas foram recalculadas
    uma vez por `migrar_assinaturas_eproc`."""
    if not isinstance(intimacao, dict):
        return intimacao
    if eh_eproc(sistema):           # o eproc de qualquer tribunal
        return {k: v for k, v in intimacao.items() if k not in VOLATEIS_EPROC}
    if "situacao" not in intimacao:
        return intimacao
    return {k: ("" if k in VOLATEIS_PROJUDI else v) for k, v in intimacao.items() if k not in ("situacao", "grau")}


def mesclar_intimacoes(novas, guardadas, sistema=None):
    """Intimação já conhecida mantém o registro guardado; da lista nova vêm só a situação e os dados do prazo."""
    volateis = VOLATEIS_EPROC if eh_eproc(sistema) else (*VOLATEIS_PROJUDI, "situacao")
    conhecidas = {}
    for a in guardadas or []:
        if isinstance(a, dict):
            conhecidas.setdefault((renuncia.chave(a), a.get("grau") == 2, a.get("origem_ato")), a)
    out = []
    for i in novas or []:
        a = conhecidas.get((renuncia.chave(i), i.get("grau") == 2, i.get("origem_ato"))) if isinstance(i, dict) and "situacao" in i else None
        if a is not None:
            i = {**i, **{k: v for k, v in a.items() if k not in volateis}}
        out.append(i)
    return out


def assinatura(intimacoes, sistema=None):
    base = sorted(json.dumps(estavel(i, sistema), sort_keys=True, ensure_ascii=False) for i in intimacoes or [])
    return hashlib.sha1(json.dumps(base, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def migrar_assinaturas_eproc():
    """Uma vez: as assinaturas do eproc deixam de contar as datas do prazo. Recalcula a do processo, a da peça gerada
    e a do protocolo quando valem para as intimações atuais (quem já mudou de intimação continua diferente).
    Só o eproc do TJPR ("eproc"): os demais tribunais entraram depois e já nasceram com a regra nova."""
    with db.conexao() as con:
        con.execute("BEGIN IMMEDIATE")
        for r in con.execute("SELECT id, dados, assinatura, assinatura_gerada FROM processos WHERE sistema='eproc'").fetchall():
            intimacoes = (_j(r["dados"], {}) or {}).get("intimacoes") or []
            antiga, nova = assinatura(intimacoes), assinatura(intimacoes, "eproc")
            if r["assinatura"] != antiga or antiga == nova:
                continue
            con.execute("UPDATE processos SET assinatura=?, assinatura_gerada=CASE WHEN assinatura_gerada=? THEN ? "
                        "ELSE assinatura_gerada END WHERE id=?", (nova, antiga, nova, r["id"]))
            con.execute("UPDATE protocolos_eproc SET assinatura=? WHERE processo_id=? AND assinatura=?", (nova, r["id"], antiga))


def sem_renunciadas(intimacoes, renunciadas):
    """As intimações sem as que tiveram o prazo renunciado: depois da renúncia, o Projudi as tira da Mesa."""
    return [i for i in intimacoes or [] if not (isinstance(i, dict) and renuncia.chave(i) in renunciadas)]


def coleta_confere(processo, con=None, *, aceitar_renunciadas=True):
    pacote = Path(processo["pasta"]) / "pacote.json" if processo["pasta"] else None
    if not pacote or not pacote.is_file():
        return True
    dados = _j(pacote.read_text(encoding="utf-8"), {}) or {}
    if not isinstance(dados, dict):
        return False
    intimacoes = dados.get("intimacoes")
    if assinatura(intimacoes, processo["sistema"]) == processo["assinatura"]:
        return True
    # A coleta continua valendo para as intimações que restaram depois de uma renúncia (uma por vez, no Projudi).
    if not aceitar_renunciadas or processo["sistema"] != "projudi":
        return False
    if con is None:
        with db.conexao() as con:
            feitas = renuncia.renunciadas(con, processo["id"])
    else:
        feitas = renuncia.renunciadas(con, processo["id"])
    atuais = (_j(processo["dados"], {}) or {}).get("intimacoes") or []
    return bool(feitas) and (assinatura(sem_renunciadas(intimacoes, feitas), "projudi")
                             == assinatura(sem_renunciadas(atuais, feitas), "projudi"))


def opcoes_lista(sistema):
    if sistema == "projudi":
        return {"incluirSociedade": db.cfg_ler("projudi_sociedade", "1") == "1", "incluirLidas": True,
                "incluirGrau": True}
    return {"incluirPendentes": True}


def recuperar():
    """Processos interrompidos por reinício do servidor."""
    protocolo.recuperar()
    eproc.recuperar()
    renuncia.recuperar()
    marcadores = ",".join("?" * len(EM_ANDAMENTO))
    db.executar(f"UPDATE processos SET status='erro', mensagem='Interrompido: o servidor foi reiniciado. "
                f"Tente de novo.' WHERE status IN ({marcadores})", EM_ANDAMENTO)


# -------------------------------------------------------------------- listas
def gravar_lista(sistema, processos, avisos, mensagem, marcar_ausentes=True, nao_lidas=()):
    """Grava a lista lida no tribunal: a fila do aplicativo mostra exatamente os processos dela (`presente=1`). Com
    leitura incompleta (`marcar_ausentes=False`), quem não apareceu continua na lista: faltou ler, não saiu da Mesa.
    `nao_lidas`: situações cuja lista falhou (ex.: pendentes do eproc); as intimações guardadas nelas continuam."""
    agora = db.agora()
    numeros = []
    with db.conexao() as con:
        for p in processos:
            numero = (p.get("numero") or "").strip()
            if not numero or numero in numeros:
                continue
            numeros.append(numero)
            atual = con.execute("SELECT id, dados, assinatura, assinatura_gerada FROM processos WHERE sistema=? AND numero=?",
                                (sistema, numero)).fetchone()
            intimacoes = p.get("intimacoes") or []
            if atual:
                guardadas = (_j(atual["dados"], {}) or {}).get("intimacoes") or []
                intimacoes = mesclar_intimacoes(intimacoes, guardadas, sistema)
                if nao_lidas:
                    lidas = {renuncia.chave(i) for i in intimacoes if isinstance(i, dict)}
                    intimacoes += [i for i in guardadas if isinstance(i, dict) and i.get("situacao") in nao_lidas
                                   and renuncia.chave(i) not in lidas]
            dados = {"url": p.get("url") or "", "intimacoes": intimacoes}
            capa_guardada = atual and (_j(atual["dados"], {}) or {}).get("capa")
            if isinstance(capa_guardada, dict):
                dados["capa"] = capa_guardada        # classe e juízo da capa coletada (capa.py)
            ass = assinatura(dados["intimacoes"], sistema)
            if atual:
                gerada = atual["assinatura_gerada"]
                if sistema == "projudi" and gerada and gerada == atual["assinatura"] != ass:
                    # Só saíram intimações com o prazo renunciado: a análise continua valendo para as que restaram,
                    # que podem ter a renúncia feita uma de cada vez sem nova análise.
                    guardadas = (_j(atual["dados"], {}) or {}).get("intimacoes") or []
                    feitas = renuncia.renunciadas(con, atual["id"])
                    restantes = sem_renunciadas(intimacoes, feitas)
                    if feitas and restantes and (assinatura(sem_renunciadas(guardadas, feitas), sistema)
                                                 == assinatura(restantes, sistema)):
                        gerada = ass
                con.execute("UPDATE processos SET dados=?, assinatura=?, assinatura_gerada=?, presente=1, arquivado=0, "
                            "atualizado_em=? WHERE id=?", (db.json_texto(dados), ass, gerada, agora, atual["id"]))
            else:
                con.execute("INSERT INTO processos(sistema, numero, dados, assinatura, presente, visto_em, "
                            "atualizado_em, status) VALUES(?,?,?,?,1,?,?,'nova')",
                            (sistema, numero, db.json_texto(dados), ass, agora, agora))
        if not marcar_ausentes:
            pass
        elif numeros:
            con.execute(f"UPDATE processos SET presente=0 WHERE sistema=? AND presente=1 AND numero NOT IN "
                        f"({','.join('?' * len(numeros))})", (sistema, *numeros))
        else:
            con.execute("UPDATE processos SET presente=0 WHERE sistema=?", (sistema,))
        con.execute("INSERT INTO listas(sistema, atualizado_em, mensagem, avisos) VALUES(?,?,?,?) "
                    "ON CONFLICT(sistema) DO UPDATE SET atualizado_em=excluded.atualizado_em, "
                    "mensagem=excluded.mensagem, avisos=excluded.avisos",
                    (sistema, agora, mensagem, db.json_texto(avisos or [])))


def _erro_lista(sistema, mensagem):
    atual = db.um("SELECT * FROM listas WHERE sistema=?", (sistema,))
    db.executar("INSERT INTO listas(sistema, atualizado_em, mensagem, avisos) VALUES(?,?,?,?) "
                "ON CONFLICT(sistema) DO UPDATE SET mensagem=excluded.mensagem, avisos=excluded.avisos",
                (sistema, atual["atualizado_em"] if atual else None, "erro", db.json_texto([mensagem])))


def atualizar_lista(sistema):
    with _TRAVA:
        if ATUALIZANDO[sistema]:
            return False
        ATUALIZANDO[sistema] = True

    def tarefa():
        ok = False
        try:
            nav = sistemas.navegador(sistema)
            r = nav.executar("listar", opcoes_lista(sistema), timeout=1200)
            gravar_lista(sistema, r["processos"], r["avisos"], f"{len(r['processos'])} processo(s)",
                         marcar_ausentes=not r.get("incompleta"), nao_lidas=r.get("nao_lidas") or ())
            ok = True
        except TimeoutError:
            _erro_lista(sistema, "A leitura da lista no tribunal demorou demais. O sistema tenta de novo sozinho em "
                                 "alguns minutos.")
        except Exception as e:  # noqa: BLE001
            if not isinstance(e, sistemas.ErroSistema):
                traceback.print_exc()
            _erro_lista(sistema, mensagem_amigavel(e)[:500])
        finally:
            ultimo = LISTA_RESULTADO[sistema]
            ultimo.update(fim=time.time(), ok=ok, falhas=0 if ok else ultimo["falhas"] + 1)
            ATUALIZANDO[sistema] = False
    threading.Thread(target=tarefa, daemon=True, name=f"lista-{sistema}").start()
    return True


def estado_listas():
    out = {}
    for s in SISTEMAS:
        r = db.um("SELECT * FROM listas WHERE sistema=?", (s,)) or {}
        total = db.um("SELECT COUNT(*) AS n FROM processos WHERE sistema=? AND presente=1", (s,))["n"]
        out[s] = {"atualizando": ATUALIZANDO[s], "atualizado_em": r.get("atualizado_em"),
                  "mensagem": r.get("mensagem"), "avisos": _j(r.get("avisos"), []), "total": total,
                  "fila": FILA_COLETA[s].qsize(), "navegador": sistemas.estado(s)}
    out["analise"] = {"fila": FILA_ANALISE.qsize()}
    return out


# ------------------------------------------------------------------ consulta
def origem_somente_lista(r):
    if not r:
        return False
    if r["sistema"] in ORIGENS_2G:
        return True
    if r["sistema"] != "projudi":
        return False
    atos = (_j(r["dados"], {}) or {}).get("intimacoes") or []
    return any(isinstance(a, dict) and a.get("origem_ato") == "recurso" for a in atos)

def recurso_projudi_coletavel(r):
    if not r or r["sistema"] != "projudi" or not origem_somente_lista(r):
        return False
    dados = _j(r["dados"], {}) or {}
    try:
        u = urlsplit(dados.get("url") or "")
        return (u.scheme == "https" and u.netloc == "projudi.tjpr.jus.br"
                and u.path == "/projudi/processo/recursal/recurso.do" and not u.fragment
                and re.fullmatch(r"_tj=[a-fA-F0-9]+", u.query) is not None)
    except ValueError:
        return False


def _bloqueia_coleta(r):
    return origem_somente_lista(r) and not recurso_projudi_coletavel(r)


def _intimacoes_publicas(r, dados):
    atos = dados.get("intimacoes") or []
    if r["sistema"] != "projudi" or not any(isinstance(a, dict) and a.get("origem_ato") == "recurso" for a in atos):
        return atos
    chaves = _j(db.cfg_ler("projudi_2g_atos_confirmados", "[]"), []) or []
    return [{**a, "grau": 2} if isinstance(a, dict) and a.get("origem_ato") == "recurso"
            and f'{r["numero"]}:{renuncia.chave(a)}' in chaves else a for a in atos]

def _publico(r, nomes, renuncias=()):
    dados = _j(r.get("dados"), {}) or {}
    res = _j(r.get("resultado"), {}) or {}
    res = res if isinstance(res, dict) else {}
    prazo = res.get("prazo") if isinstance(res.get("prazo"), dict) else {}
    return {
        "id": r["id"], "sistema": r["sistema"], "numero": r["numero"],
        "intimacoes": _intimacoes_publicas(r, dados),
        "somente_lista": _bloqueia_coleta(r),
        "somente_leitura": recurso_projudi_coletavel(r),
        "presente": bool(r["presente"]),
        "status": r["status"], "mensagem": r.get("mensagem") or "",
        "estado_protocolo": r.get("estado_protocolo"), "protocolo": r.get("recibo"),
        "mensagem_protocolo": r.get("mensagem_protocolo"),
        "ciencia_protocolo": bool(r.get("ciencia")), "tem_protocolo_incerto": bool(r.get("protocolo_incerto")),
        "prazo_correndo": bool(r.get("prazo_correndo")),
        "tem_renuncia_incerta": any(t["estado"] == "incerto" for t in renuncias),
        **(renuncia.resumo(r, res, dados.get("intimacoes") or [], renuncias) if r["sistema"] == "projudi" else {}),
        **(eproc_renuncia.resumo(r) if eh_eproc(r["sistema"]) else {}),
        "capa": capa.exibicao(r["sistema"], dados),
        "bloqueado_por": r.get("bloqueado_por"), "bloqueado_nome": nomes.get(r.get("bloqueado_por")),
        "bloqueado_em": r.get("bloqueado_em"), "visto_em": r.get("visto_em"), "atualizado_em": r.get("atualizado_em"),
        "versao": r.get("versao") or 0,
        "nova_intimacao": bool(r.get("assinatura_gerada") and r.get("assinatura") != r.get("assinatura_gerada")),
        "analise_atual": bool(r.get("assinatura") and r["assinatura"] == r.get("assinatura_gerada")),
        "tem_coleta": bool(r.get("pasta") and (Path(r["pasta"]) / "pacote.md").is_file()),
        "resumo": {"providencia": _texto(res.get("providencia")), "cliente": _texto(res.get("cliente")),
                   "gerar_peca": res.get("gerar_peca"), "depende_do_cliente": res.get("depende_do_cliente"),
                   "tem_mensagem_cliente": bool(_texto(res.get("mensagem_cliente")).strip()),
                   "tem_regra_sugerida": bool(_texto(res.get("regra_sugerida")).strip()),
                   "termo": _texto(prazo.get("termo_final_estimado"))} if res else None,
        "arquivos": _j(r.get("arquivos"), []) or [],
        "tem_orientacao": bool((r.get("orientacao") or "").strip()),
    }


def _texto(valor):
    return valor if isinstance(valor, str) else ""


def _lista_textos(valor):
    if isinstance(valor, str):
        valor = [valor]
    return [str(x) for x in valor if str(x).strip()] if isinstance(valor, list) else []


def normalizar_resultado(res):
    """A IA pode devolver um campo com o tipo errado (ex.: lista em vez de texto). Corrige antes de gravar: um
    resultado malformado não pode derrubar a mesa da equipe inteira."""
    if not isinstance(res, dict):
        return {}
    for k in ("providencia", "justificativa", "cliente", "polo_cliente", "parte_contraria", "fase", "ato_pendente",
              "modelo_utilizado", "mensagem_cliente", "regra_sugerida", "motivo_sem_peca", "nome_arquivo"):
        if k in res and not isinstance(res[k], str):
            res[k] = "; ".join(_lista_textos(res[k])) if isinstance(res[k], list) else ""
    for k in ("documentos_anexar", "riscos", "observacoes"):
        if k in res:
            res[k] = _lista_textos(res[k])
    for k in ("prazo", "calculo"):
        if k in res and not isinstance(res[k], dict):
            res[k] = {}
    return res


def _nomes():
    return {u["id"]: u["nome"] for u in db.todos("SELECT id, nome FROM usuarios")}


# O app abriu a intimação (ciência) e o protocolo ou a renúncia não terminaram: o prazo corre no tribunal.
PRAZO_CORRENDO = ("(EXISTS(SELECT 1 FROM protocolos_projudi x WHERE x.processo_id=p.id AND x.ciencia=1 AND x.recibo IS NULL "
                  "AND x.estado IN ('falhou','incerto')) OR EXISTS(SELECT 1 FROM renuncias_projudi y WHERE "
                  "y.processo_id=p.id AND y.ciencia=1 AND y.recibo IS NULL AND y.estado IN ('falhou','incerto')))")

# O protocolo do eproc da intimação atual é uma renúncia ao prazo (e não uma petição).
RENUNCIA_EPROC = ("COALESCE((SELECT e.renuncia FROM protocolos_eproc e WHERE e.processo_id=p.id "
                  "AND e.assinatura=p.assinatura), 0)")


def listar_fila(sistema):
    """A fila reproduz a lista do tribunal: só os processos que estavam nela na última leitura. O que já tem protocolo
    no tribunal sai da lista na hora, sem esperar a próxima leitura: a intimação cumprida (petição protocolada, no
    Projudi ou no eproc) e a intimação com o prazo renunciado (no eproc, pelo mesmo registro do protocolo). O histórico
    continua na página do processo."""
    sql = f"""SELECT p.*, t.estado AS estado_protocolo, t.ciencia, t.recibo, t.mensagem AS mensagem_protocolo,
             {PRAZO_CORRENDO} AS prazo_correndo, {RENUNCIA_EPROC} AS renuncia_eproc_atual,
             EXISTS(SELECT 1 FROM resumo_protocolos h WHERE h.processo_id=p.id AND h.estado='incerto') AS protocolo_incerto FROM processos p
             LEFT JOIN resumo_protocolos t ON t.processo_id=p.id AND t.assinatura=p.assinatura
             WHERE sistema=? AND presente=1"""
    nomes = _nomes()
    processos = [r for r in db.todos(sql + " ORDER BY p.id", (sistema,)) if not r.get("recibo")]
    renuncias = renuncia.registros([p["id"] for p in processos]) if sistema == "projudi" else {}
    fila = []
    for r in processos:
        historico = renuncias.get(r["id"], ())
        r = _sem_renunciadas(r, historico)
        if r:
            fila.append(_publico(r, nomes, historico))
    return fila


def _sem_renunciadas(r, historico):
    """O processo sem as intimações com o prazo já renunciado; None se todas foram renunciadas. As intimações e a
    situação de cada renúncia (`renuncia_atos`) saem juntas, porque a tela casa uma com a outra pela posição."""
    renunciadas = {t["chave"] for t in historico if t["estado"] == "cumprido" and t.get("recibo")}
    if not renunciadas:
        return r
    dados = _j(r.get("dados"), {}) or {}
    atos = dados.get("intimacoes") or []
    restantes = [a for a in atos if renuncia.chave(a) not in renunciadas]
    if len(restantes) == len(atos):
        return r
    if not restantes:
        return None
    return {**r, "dados": db.json_texto({**dados, "intimacoes": restantes})}


def detalhe(pid):
    r = db.um(f"""SELECT p.*, t.estado AS estado_protocolo, t.ciencia, t.recibo, t.mensagem AS mensagem_protocolo,
                 {PRAZO_CORRENDO} AS prazo_correndo, {RENUNCIA_EPROC} AS renuncia_eproc_atual
                 FROM processos p LEFT JOIN resumo_protocolos t
                 ON t.processo_id=p.id AND t.assinatura=p.assinatura WHERE p.id=?""", (pid,))
    if not r:
        return None
    renuncias = renuncia.registros([pid])[pid] if r["sistema"] == "projudi" else []
    out = _publico(r, _nomes(), renuncias)
    out["orientacao"] = r.get("orientacao") or ""
    out["resultado"] = {k: v for k, v in (_j(r.get("resultado"), {}) or {}).items()
                        if k not in ("_sessao", "_contexto_sessao")}
    if r["sistema"] == "projudi":
        historico = db.todos("""SELECT t.id, t.assinatura, t.versao, t.tipo, t.urgente, t.estado, t.ciencia, t.recibo,
                                t.mensagem, t.atualizado_em, t.titular, t.usuario_id, u.nome AS usuario
                                FROM protocolos_projudi t LEFT JOIN usuarios u ON u.id=t.usuario_id
                                WHERE t.processo_id=? ORDER BY t.id DESC""", (pid,))
        atual = next((t for t in historico if t["assinatura"] == r["assinatura"]), {})
        out.update(assinatura=r["assinatura"], estado_protocolo=atual.get("estado"), protocolo=atual.get("recibo"),
                   tem_protocolo_incerto=any(t["estado"] == "incerto" for t in historico),
                   protocolos=historico, renuncias=renuncias, certificado=certificado.info(), tipos_documento=protocolo.TIPOS,
                   tipo_sugerido=protocolo.sugerir_tipo(out["resultado"]))
    elif eh_eproc(r["sistema"]):
        historico = eproc.historico(pid)
        out.update(assinatura=r["assinatura"], protocolos=historico,
                   tem_protocolo_incerto=any(t["estado"] == "incerto" for t in historico))
        out.update(eproc_renuncia.resumo({**r, "protocolo_incerto": out["tem_protocolo_incerto"]}))
    out["versoes"] = db.todos("""SELECT v.versao, v.adendo, v.criado_em, v.arquivos, u.nome AS usuario FROM versoes v
                                 LEFT JOIN usuarios u ON u.id = v.usuario_id WHERE v.processo_id=? ORDER BY v.versao DESC""",
                              (pid,))
    for v in out["versoes"]:
        v["arquivos"] = _j(v["arquivos"], [])
    pasta = Path(r["pasta"]) if r.get("pasta") else None
    if pasta and (pasta / "pacote.json").exists():
        pac = _j((pasta / "pacote.json").read_text(encoding="utf-8"), {}) or {}
        out["coleta"] = {"coletado_em": pac.get("coletado_em"), "eventos": len(pac.get("eventos") or []),
                         "origem": pac.get("origem") or "documentos",
                         "paginas": (pac.get("exportacao") or {}).get("paginas"),
                         "documentos": [{"ref": d.get("ref"), "rotulo": d.get("rotulo"), "data": d.get("data"),
                                         "motivo": d.get("motivo"), "sem_texto": d.get("sem_texto"), "ocr": d.get("ocr"),
                                         "integra": d.get("integra", True),
                                         "arquivo": d.get("arquivo") or d.get("txt")}
                                        for d in pac.get("documentos") or []],
                         "avisos": pac.get("avisos") or []}
    return out


# ------------------------------------------------------------ bloqueio/fila
class Recusado(Exception):
    pass


def _pode_mexer(r, usuario):
    return not _bloqueia_coleta(r) and (not r.get("bloqueado_por") or r["bloqueado_por"] == usuario["id"])


def processar(ids, modo, usuario, orientacao=None, adendo="", salvar_regra=False):
    if modo not in MODOS:
        raise Recusado("Modo inválido.")
    nomes = _nomes()
    rel = {"enfileirados": [], "bloqueados": [], "ignorados": []}
    marcadores = ",".join("?" * len(EM_ANDAMENTO))
    for pid in ids:
        r = carregar(int(pid))
        if not r:
            continue
        if _bloqueia_coleta(r):
            rel["ignorados"].append({"numero": r["numero"], "motivo": "fonte de 2º grau somente para listagem"})
            continue
        if r["status"] in EM_ANDAMENTO:
            rel["ignorados"].append({"numero": r["numero"], "motivo": "já está em andamento"})
            continue
        if not _pode_mexer(r, usuario):
            rel["bloqueados"].append({"numero": r["numero"], "por": nomes.get(r["bloqueado_por"], "outro usuário")})
            continue
        if modo in ("analisar", "ajustar") and not (r.get("pasta") and (Path(r["pasta"]) / "pacote.md").exists()):
            modo_efetivo = "gerar"
        else:
            modo_efetivo = modo
        _, n = db.executar(f"UPDATE processos SET bloqueado_por=?, bloqueado_em=COALESCE(CASE WHEN bloqueado_por=? "
                           f"THEN bloqueado_em END, ?), status='na_fila', mensagem='Na fila', atualizado_em=? "
                           f"WHERE id=? AND (bloqueado_por IS NULL OR bloqueado_por=?) AND status NOT IN ({marcadores})",
                           (usuario["id"], usuario["id"], db.agora(), db.agora(), r["id"], usuario["id"], *EM_ANDAMENTO))
        if not n:
            rel["bloqueados"].append({"numero": r["numero"], "por": "outro usuário"})
            continue
        if orientacao is not None:
            db.executar("UPDATE processos SET orientacao=? WHERE id=?", (orientacao.strip()[:4000], r["id"]))
        pedido = next(_PEDIDOS)
        JOBS[r["id"]] = pedido
        job = {"id": r["id"], "pedido": pedido, "modo": modo_efetivo, "usuario_id": usuario["id"],
               "adendo": adendo.strip()[:4000], "salvar_regra": bool(salvar_regra)}
        if modo_efetivo in ("analisar", "ajustar"):
            job["pasta"] = r["pasta"]
            FILA_ANALISE.put(job)
        else:
            FILA_COLETA[r["sistema"]].put(job)
        rel["enfileirados"].append(r["numero"])
    return rel


def _atribuir(pid, usuario, novo, dados):
    with db.conexao() as con:
        con.execute("BEGIN IMMEDIATE")
        r = con.execute("SELECT status, bloqueado_por FROM processos WHERE id=?", (pid,)).fetchone()
        if not r:
            raise Recusado("Processo não encontrado.")
        if r["status"] in EM_ANDAMENTO:
            raise Recusado("Aguarde o fim do processamento para alterar o responsável.")
        atual = r["bloqueado_por"]
        if atual == novo:
            return
        if dados and "responsavel_esperado" in dados and dados["responsavel_esperado"] != atual:
            raise Recusado("O responsável mudou. Confira o cadeado atualizado.")
        if atual is not None and atual != usuario["id"] and not usuario.get("admin"):
            raise Recusado("Outro usuário está trabalhando neste processo.")
        agora = db.agora()
        con.execute("UPDATE processos SET bloqueado_por=?, bloqueado_em=?, atualizado_em=? WHERE id=?",
                    (novo, agora if novo is not None else None, agora, pid))


def liberar(pid, usuario, dados=None):
    _atribuir(pid, usuario, None, dados)


def assumir(pid, usuario, dados=None):
    _atribuir(pid, usuario, usuario["id"], dados)


def salvar_orientacao(pid, usuario, texto):
    r = carregar(pid)
    if not r:
        raise Recusado("Processo não encontrado.")
    if not _pode_mexer(r, usuario):
        raise Recusado("Outro usuário está trabalhando neste processo.")
    _, n = db.executar("UPDATE processos SET orientacao=? WHERE id=? AND (bloqueado_por IS NULL OR bloqueado_por=?)",
                       ((texto or "").strip()[:4000], pid, usuario["id"]))
    if not n:
        raise Recusado("O responsável mudou. Atualize o processo.")


def cancelar(pid, usuario):
    r = carregar(pid)
    if not r:
        raise Recusado("Processo não encontrado.")
    if r["status"] == "protocolando":
        raise Recusado("Aguarde o resultado do protocolo no tribunal.")
    if not _pode_mexer(r, usuario) and not usuario.get("admin"):
        raise Recusado("Outro usuário está trabalhando neste processo.")
    if JOBS.get(pid):
        CANCELAR.add(JOBS[pid])
    analise.cancelar(f"p{pid}")
    _, n = db.executar("UPDATE processos SET status='cancelado', mensagem='Cancelado.', atualizado_em=? "
                       "WHERE id=? AND status='na_fila'", (db.agora(), pid))
    if not n and r["status"] in EM_ANDAMENTO:
        _mensagem(pid, "Cancelamento pedido. O processamento para ao fim da etapa atual.")


# ------------------------------------------------------------------- coleta
def _cancelado(job):
    """Verdadeiro se o job deve parar: foi cancelado ou outro pedido do mesmo processo o substituiu."""
    pid, pedido = job["id"], job.get("pedido")
    if JOBS.get(pid) != pedido:
        return True                       # substituído: o pedido novo responde pela situação do processo
    if pedido in CANCELAR:
        CANCELAR.discard(pedido)
        _status(pid, "cancelado", "Cancelado.")
        return True
    return False


def _pedido_vale(job):
    return JOBS.get(job["id"]) == job.get("pedido") and job.get("pedido") not in CANCELAR


def _iniciar(job, status, mensagem):
    """Tira o processo da fila para a etapa. Não começa se o pedido foi cancelado ou substituído no caminho."""
    if _cancelado(job):
        return False
    if job.get("pedido") is None:            # chamada direta (sem passar pela fila)
        _status(job["id"], status, mensagem)
        return True
    _, n = db.executar("UPDATE processos SET status=?, mensagem=?, atualizado_em=? WHERE id=? AND status='na_fila'",
                       (status, mensagem[:600], db.agora(), job["id"]))
    return bool(n)


def _interromper_se_cancelado(job):
    if _cancelado(job):
        raise Interrompido()


class Interrompido(Exception):
    """Cancelamento percebido no meio de uma etapa longa (ex.: OCR)."""


def mensagem_amigavel(e):
    """Texto do erro para o advogado: sem nome de exceção nem detalhe técnico."""
    if isinstance(e, TimeoutError):
        return "O tribunal demorou demais para responder. Tente de novo mais tarde."
    if isinstance(e, (sistemas.ErroSistema, analise.ErroAnalise, RuntimeError, Recusado)) and str(e).strip():
        return str(e).strip()
    return "Falha inesperada no servidor. Tente de novo; se repetir, avise o administrador."


def _detalhe(e):
    """Motivo curto para os avisos da coleta (vazio quando é uma falha técnica sem explicação útil)."""
    if isinstance(e, TimeoutError):
        return "o tribunal demorou demais para responder"
    if isinstance(e, (sistemas.ErroSistema, exportacao.ErroExportacao, RuntimeError)) and str(e).strip():
        return str(e).strip().rstrip(".")[:300]
    return ""



def _coletar(job):
    pid = job["id"]
    r = carregar(pid)
    if not r:
        return
    sistema = r["sistema"]
    nav = sistemas.navegador(sistema)
    dados = _j(r["dados"], {}) or {}
    processo = {"numero": r["numero"], "url": dados.get("url") or "", "intimacoes": dados.get("intimacoes") or []}
    recurso = recurso_projudi_coletavel(r)
    if recurso:
        processo["recurso"] = True
    opcoes = {"maxDocs": db.cfg_int("max_docs", 20, 5, 40), "pausaMs": 300}
    pasta = TRABALHO / analise.slug_processo(sistema, r["numero"])
    if not _iniciar(job, "coletando", f"{NOME_SISTEMA[sistema]}: abrindo o processo pelo número…"):
        return
    progresso = lambda t: _mensagem(pid, t)  # noqa: E731
    pacote, aviso = None, ""
    if recurso or (db.cfg_ler("coleta_modo", "exportacao") or "exportacao") == "exportacao":
        try:
            pacote, processo = _coletar_exportacao(nav, sistema, processo, opcoes, pasta, job, progresso)
        except (sistemas.ErroLogin, Interrompido):
            raise
        except TimeoutError:
            # O navegador ainda pode estar no meio do download: não emenda outra leitura atrás dele.
            raise RuntimeError("O tribunal demorou demais para entregar o processo completo. Tente de novo mais tarde.") from None
        except Exception as e:  # noqa: BLE001 - a leitura documento a documento continua disponível para 1º grau
            if recurso:
                raise
            if isinstance(e, sistemas.ErroSistema) and _erro_de_acesso(e):
                raise
            if not isinstance(e, (sistemas.ErroSistema, exportacao.ErroExportacao, RuntimeError)):
                traceback.print_exc()
            detalhe = _detalhe(e)
            aviso = ("Não foi possível usar o processo completo gerado pelo tribunal"
                     + (f" ({detalhe})" if detalhe else "") + ". Os documentos foram lidos um a um.")
            _mensagem(pid, aviso)
    if pacote is None:
        _interromper_se_cancelado(job)
        pacote, processo = _executar_no_processo(nav, sistema, processo, "coletar", opcoes, progresso=progresso)
        if aviso:
            pacote.setdefault("avisos", []).insert(0, aviso)
    _interromper_se_cancelado(job)
    # O sistema do pacote é o do processo (a análise usa o nome do tribunal e as regras do eproc ou do Projudi).
    pacote["sistema"] = sistema

    def progresso_pacote(texto):                 # o OCR pode levar minutos: o cancelamento vale entre as páginas
        _interromper_se_cancelado(job)
        _mensagem(pid, texto)
    salvo = analise.salvar_pacote(pacote, pasta, progresso=progresso_pacote, cancelado=lambda: not _pedido_vale(job))
    db.executar("UPDATE processos SET pasta=? WHERE id=?", (str(pasta), pid))
    try:
        capa.gravar(pid, sistema, salvo)      # classe e juízo da capa, para a lista
    except Exception:  # noqa: BLE001 - a exibição nunca derruba a coleta
        traceback.print_exc()
    ndocs = len(salvo.get("documentos") or [])
    if job["modo"] == "coletar":
        destino = gerador.pasta_do_dia("Pacotes")
        nome = gerador.nome_unico(destino, gerador.limpar_nome(f"Pacote {r['numero']}"), [".md", ".zip", ".pdf"])
        shutil.copyfile(pasta / "pacote.md", destino / f"{nome}.md")
        zipado = shutil.make_archive(str(destino / nome), "zip", root_dir=str(pasta), base_dir="documentos")
        arquivos = [{"tipo": "pacote", "rotulo": "Pacote (.md)", "nome": f"{nome}.md",
                     "caminho": (destino / f"{nome}.md").relative_to(SAIDA).as_posix()},
                    {"tipo": "documentos", "rotulo": "Documentos (.zip)", "nome": Path(zipado).name,
                     "caminho": Path(zipado).relative_to(SAIDA).as_posix()}]
        exportados = sorted((pasta / "exportacao").glob("exportacao_*.pdf")) if salvo.get("origem") == "exportacao" else []
        for i, origem in enumerate(exportados, 1):
            alvo = destino / (f"{nome}.pdf" if len(exportados) == 1 else f"{nome} parte {i}.pdf")
            try:
                os.link(origem, alvo)          # mesmo disco: não duplica o arquivo
            except OSError:
                shutil.copyfile(origem, alvo)
            arquivos.append({"tipo": "processo_completo", "nome": alvo.name,
                             "rotulo": "Processo completo (.pdf)" + (f" parte {i}" if len(exportados) > 1 else ""),
                             "caminho": alvo.relative_to(SAIDA).as_posix()})
        db.executar("UPDATE processos SET arquivos=? WHERE id=?", (db.json_texto(arquivos), pid))
        _status(pid, "coletado", f"{ndocs} documento(s) coletado(s); sem análise.")
        return
    if _cancelado(job):
        return
    job["pasta"] = str(pasta)
    _status(pid, "na_fila", f"{ndocs} documento(s) coletado(s); aguardando a análise…")
    FILA_ANALISE.put(job)


def _erro_de_acesso(erro):
    """Falha do acesso ao tribunal (login, cadastro, tribunal fora do ar ou sem rede): outra forma de ler os autos
    também falharia, então a coleta para com a mensagem do acesso."""
    if isinstance(erro, (sistemas.ErroInstabilidade, sistemas.ErroConfiguracao)):
        return True
    texto = str(erro)
    return "login" in texto.lower() or "Cadastre" in texto or "CAPTCHA" in texto


def _executar_no_processo(nav, sistema, processo, comando, opcoes, timeout=2400, progresso=None):
    """Executa o comando no processo. O endereço do processo pode expirar com a sessão: se falhar, relê a lista e
    tenta mais uma vez. Devolve (resultado, processo com o endereço usado)."""
    try:
        return nav.executar(comando, processo, opcoes, timeout=timeout, progresso=progresso), processo
    except (sistemas.ErroLogin, sistemas.ErroExportacaoTribunal, TimeoutError):
        # Falha da exportação ou tempo esgotado (o navegador pode seguir ocupado): não é endereço vencido.
        raise
    except Exception as e:  # noqa: BLE001
        if isinstance(e, sistemas.ErroSistema) and _erro_de_acesso(e):
            raise
        r = nav.executar("listar", opcoes_lista(sistema), timeout=1200)
        gravar_lista(sistema, r["processos"], r["avisos"], f"{len(r['processos'])} processo(s)",
                     marcar_ausentes=not r.get("incompleta"))
        novo = next((x for x in r["processos"] if x.get("numero") == processo["numero"]), None)
        if not novo:
            raise RuntimeError("O processo não abriu no tribunal e não está mais na lista de intimações.") from None
        # As intimações gravadas (mescladas com as já conhecidas) mantêm a assinatura do processo.
        gravado = db.um("SELECT dados FROM processos WHERE sistema=? AND numero=?", (sistema, processo["numero"])) or {}
        intimacoes = (_j(gravado.get("dados"), {}) or {}).get("intimacoes") or novo.get("intimacoes")
        processo = {**processo, "url": novo.get("url"), "intimacoes": intimacoes or processo["intimacoes"]}
        return nav.executar(comando, processo, opcoes, timeout=timeout, progresso=progresso), processo


def _coletar_exportacao(nav, sistema, processo, opcoes, pasta, job=None, progresso=None):
    """Autos inteiros pela exportação do próprio sistema; o que ela não trouxer é lido documento a documento."""
    destino = pasta / "exportacao"
    shutil.rmtree(destino, ignore_errors=True)
    destino.mkdir(parents=True, exist_ok=True)
    opcoes_exp = {**opcoes, "destino": str(destino)}
    intervalo = (db.cfg_ler("exportacao_intervalo_ms", "") or "").strip()     # interno (testes); padrão no coletor
    if intervalo.isdigit():
        opcoes_exp["intervaloExportacaoMs"] = int(intervalo)
    r, processo = _executar_no_processo(nav, sistema, processo, "exportar", opcoes_exp, timeout=3600, progresso=progresso)
    pacote, faltantes = exportacao.montar(sistema, r["pacote"], r["arquivos"])
    if faltantes and processo.get("recurso"):
        raise exportacao.ErroExportacao("A exportação do recurso não trouxe todos os documentos do índice. Nenhuma peça foi gerada.")
    if faltantes:
        if job:
            _interromper_se_cancelado(job)
        prefixo = "mov." if sistema == "projudi" else "evento"
        try:
            extra = nav.executar("coletar", processo, {**opcoes, "somenteIds": faltantes, "maxDocs": len(faltantes)},
                                 timeout=2400, progresso=progresso)
            lidos = {str(d.get("id")) for d in extra.get("documentos") or []}
            pacote["documentos"] += extra.get("documentos") or []
            pacote["avisos"] += extra.get("avisos") or []
            pacote["nao_coletados"] = [f"{prefixo} {f}" for f in faltantes if str(f) not in lidos]
        except sistemas.ErroLogin:
            raise
        except Exception as e:  # noqa: BLE001
            detalhe = _detalhe(e)
            pacote["avisos"].append(f"{len(faltantes)} documento(s) não vieram no processo completo e não puderam ser "
                                    "lidos um a um" + (f" ({detalhe[:200]})" if detalhe else "") + ".")
            pacote["nao_coletados"] = [f"{prefixo} {f}" for f in faltantes]
    return pacote, processo


# ------------------------------------------------------------------ análise
def _spec_calculo(res, numero):
    c = dict(res.get("calculo") or {})
    if not c.get("necessario"):
        return None
    spec = {k: c.get(k) for k in ("criterio", "indice", "indice_anterior", "taxa_anterior", "taxa_posterior",
                                  "credor", "devedor") if c.get(k) not in (None, "")}
    spec.setdefault("criterio", "legal")
    spec.setdefault("indice", db.cfg_ler("indice_padrao", "ipca15") or "ipca15")
    spec["metodo_correcao"] = db.cfg_ler("metodo_correcao", "pro_rata") or "pro_rata"
    spec["data_calculo"] = c.get("data_calculo") or analise.hoje().isoformat()
    spec["autos"] = numero
    spec["parcelas"] = [{"descricao": p.get("descricao"), "valor": p.get("valor"), "data": p.get("data"),
                         "juros_desde": p.get("juros_desde") or None} for p in c.get("parcelas") or []]
    spec["abatimentos"] = c.get("abatimentos") or []
    spec["acrescimos"] = c.get("acrescimos") or []
    return spec


def _sem_internos(res):
    return {k: v for k, v in (res or {}).items() if not k.startswith("_")}


def _contexto_sessao(pasta):
    versao = hashlib.sha256(CLAUDE_MD.read_bytes())
    versao.update(b"\0")
    versao.update((pasta / "pacote.md").read_bytes())
    return versao.hexdigest()


def _conferir_entrega(res, pedido, corrigindo_peca):
    texto = res.get("peca")
    texto = texto.strip() if isinstance(texto, str) else ""
    if res.get("gerar_peca") is True:
        cabecalho = re.search(r"^(@(?:ENDERE[CÇ]AMENTO|AUTOS|PRE[AÂ]MBULO|T[IÍ]TULO|CENTRO)\s*:|#\s+)",
                              texto, re.I | re.M)
        corpo = any(linha.strip() and not linha.lstrip().startswith(("@", "#")) for linha in texto.splitlines())
        if cabecalho and (corpo or re.search(r"^@PRE[AÂ]MBULO:\s*\S", texto, re.I | re.M)):
            return None
        return "Entregue o texto integral da peça no campo peca, com a marcação do escritório e os pedidos."
    situacao = res.get("situacao_sem_peca")
    motivo = res.get("motivo_sem_peca")
    motivo = motivo.strip() if isinstance(motivo, str) else ""
    if res.get("gerar_peca") is False and not texto and motivo and not corrigindo_peca:
        dispensa = re.search(r"\b(não|dispens\w*|apenas|somente|só|exclusivamente|sem)\b", motivo, re.I)
        recusa = RECUSA_POR_FALTA.match(motivo)
        if situacao == "dispensa_expressa" and dispensa and not recusa and motivo.casefold() in pedido.casefold():
            return None
        if (not pedido and situacao in analise.TRIAGEM_SEM_PECA and not res.get("depende_do_cliente")
                and not recusa):
            return None
    return ("Redija a peça com os elementos confirmados, mesmo se faltar documento, cálculo ou anuência. "
            "Entregue gerar_peca=true, a peça completa no campo peca e eventuais conferências no relatório."
            + ("" if pedido or corrigindo_peca else " Se realmente não houver providência, indique a situação de "
               "triagem prevista na tarefa e identifique o ato concreto em motivo_sem_peca."))


def _analisar(job):
    pid = job["id"]
    r = carregar(pid)
    if not r or not _pedido_vale(job):
        return
    chave = f"p{pid}"
    analise.limpar_cancelamento(chave)
    pasta = Path(job.get("pasta") or r["pasta"])
    numero, sistema = r["numero"], r["sistema"]
    # A lista pode mudar enquanto a peça é redigida. Vincule a geração aos atos efetivamente coletados.
    assinatura_peca = r["assinatura"]
    pacote_json = pasta / "pacote.json"
    pacote = _j(pacote_json.read_text(encoding="utf-8"), {}) if pacote_json.is_file() else {}
    if isinstance(pacote, dict) and pacote.get("intimacoes") is not None:
        assinatura_peca = assinatura(pacote.get("intimacoes"), sistema)
    adendo = (job.get("adendo") or "").strip()
    orientacao = (r.get("orientacao") or "").strip()
    pedido = adendo or orientacao
    anterior = _j(r.get("resultado"), {}) or {}
    versao = (r.get("versao") or 0) + 1
    tentativas = db.cfg_int("tentativas_gerador", 2, 0, 4)

    provedor = db.cfg_ler("provedor_ia", "claude")
    modelo = openai_ia.modelo_externo(provedor) if provedor in ("codex", "openai") else None
    analisar_ia = partial(analise.analisar, pasta=pasta, chave_job=chave, provedor=provedor, modelo=modelo,
                          modelo_peca=aprendizado.modelo_de_rotina(pedido))

    def analisar(*args, **kwargs):
        res_ia, sessao_ia = analisar_ia(*args, **kwargs)
        return normalizar_resultado(res_ia), sessao_ia
    if not _iniciar(job, "analisando", f"Análise em andamento com {openai_ia.PROVEDORES.get(provedor, provedor)}…"):
        return
    for antiga in pasta.glob("correcao_*.md"):          # correções de versões anteriores não são contexto desta
        antiga.unlink(missing_ok=True)
    tarefa_atual = analise.escrever_tarefa(pasta, numero, sistema, orientacao, adendo,
                                          _sem_internos(anterior) if adendo else None)
    from . import relacionados
    complemento = relacionados.preparar(r, pacote, pedido, anterior, provedor, modelo,
                                        lambda: _interromper_se_cancelado(job))
    extra_autos = relacionados.contexto(complemento)
    if extra_autos:
        with (pasta / "tarefa.md").open("a", encoding="utf-8") as atual:
            atual.write(extra_autos)
        tarefa_atual += extra_autos
    prompt_novo = "Aplique a tarefa e as instruções vigentes do escritório. Entregue o JSON completo."
    # Sessão anterior não é a fonte do contexto complementar desta versão.
    contexto_sessao = _contexto_sessao(pasta) if provedor == "claude" and not extra_autos else None
    sessao = None
    if (adendo and provedor == "claude" and job.get("modo") != "gerar"
            and contexto_sessao and anterior.get("_contexto_sessao") == contexto_sessao):
        sessao = anterior.get("_sessao")
    if sessao:
        try:
            res, sessao = analisar(tarefa_atual, sessao=sessao)
        except analise.Cancelado:
            raise
        except Exception:  # noqa: BLE001 - sessão perdida: refaz do zero com a versão anterior na tarefa
            res, sessao = analisar(prompt_novo)
    else:
        res, sessao = analisar(prompt_novo)

    arquivos, calc, tentativa = [], None, 0
    corrigindo_peca = False
    modo_dem = db.cfg_ler("demonstrativo_modo", "ambos") or "ambos"
    while True:
        if _cancelado(job):
            return
        calc = None
        problema = _conferir_entrega(res, pedido, corrigindo_peca)
        if not problema and not res["gerar_peca"]:
            break
        corrigindo_peca = corrigindo_peca or res.get("gerar_peca") is True
        spec = _spec_calculo(res, numero) if not problema else None
        if spec:
            _status(pid, "calculando", "Calculando a atualização do débito…")
            try:
                calc = calculo.calcular(spec)
            except calculo.ErroCalculo as e:
                problema = f"O motor de cálculo recusou o objeto `calculo`: {e}"
        texto = ""
        if not problema:
            texto = gerador.montar_texto(res["peca"], calc, demonstrativo_no_fim=modo_dem in ("anexo", "ambos"))
            sobras = gerador.marcadores_restantes(texto)
            if sobras:
                problema = ("A peça tem marcadores sem valor: " + ", ".join("{{%s}}" % s for s in sobras) +
                            ". Use os marcadores do cálculo só quando `calculo.necessario` for true e houver parcelas.")
        if not problema:
            _status(pid, "gerando", "Gerando PDF e DOCX com o timbrado…")
            (pasta / "peca.txt").write_text(texto, encoding="utf-8")
            destino_dir = gerador.pasta_do_dia()
            nome_base = gerador.limpar_nome(res.get("nome_arquivo") or f"Petição {numero}")
            if versao > 1:
                nome_base += f" v{versao}"
            nome = gerador.nome_unico(destino_dir, nome_base, [".pdf", ".docx"])
            codigo, out, err = gerador.gerar(pasta / "peca.txt", destino_dir / nome)
            if codigo not in (0, 2) and gerador.arquivos_gerados(destino_dir / nome):
                # Só a conversão para PDF falhou (o DOCX foi gerado): a análise não se perde por isso.
                print(f"PDF não gerado para {numero}: {(err or out).strip()[-500:]}", flush=True)
                res.setdefault("observacoes", []).append("O PDF da peça não pôde ser gerado; use o arquivo Word (DOCX).")
                codigo = 0
            if codigo == 0:
                arquivos = gerador.arquivos_gerados(destino_dir / nome)
                if not arquivos:
                    print(f"Gerador sem arquivos para {numero}: {(err or out).strip()[-500:]}", flush=True)
                    raise RuntimeError("Não foi possível montar o PDF/DOCX da peça. Tente de novo; se repetir, avise o "
                                       "administrador.")
                res.pop("situacao_sem_peca", None)
                res["motivo_sem_peca"] = ""
                break
            if codigo != 2:
                print(f"Falha no gerador para {numero}: {(err or out).strip()[-500:]}", flush=True)
                raise RuntimeError("Não foi possível montar o PDF/DOCX da peça. Tente de novo; se repetir, avise o "
                                   "administrador.")
            problema = "O gerador do escritório recusou a peça:\n\n```\n" + err.strip() + "\n```"
        tentativa += 1
        if tentativa > tentativas:
            print(f"Peça recusada após {tentativas} correção(ões) em {numero}: {problema[:700]}", flush=True)
            raise RuntimeError(f"A IA não entregou uma peça válida depois de {tentativa} tentativa(s). Gere de novo ou "
                               "ajuste a orientação; o detalhe está no registro do servidor.")
        _status(pid, "corrigindo", "Corrigindo a redação da peça…")
        correcao = (f"# Correção {tentativa}\n\n{problema}\n\nReleia a orientação, as regras aplicáveis e o modelo "
                    "antes de redigir. Entregue somente o JSON completo corrigido.\n")
        (pasta / f"correcao_{tentativa}.md").write_text(correcao, encoding="utf-8")
        res, sessao = analisar(correcao, sessao=sessao, correcao=correcao, anterior=_sem_internos(res))

    if _cancelado(job):
        return
    if calc and modo_dem in ("separado", "ambos"):
        try:
            arquivos += gerador.gerar_demonstrativo(calc, f"Demonstrativo de cálculo {numero}", pasta)
        except Exception as e:  # noqa: BLE001
            print(f"Demonstrativo separado não gerado para {numero}: {e}", flush=True)
            res.setdefault("observacoes", []).append("O demonstrativo em arquivo separado não pôde ser gerado"
                                                     + ("; o cálculo está no fim da peça." if modo_dem == "ambos" else "."))
    calc_json = calculo.para_json(calc) if calc else None
    relacionados.registrar(complemento, numero, versao, res, arquivos)
    destino_rel = gerador.pasta_do_dia("Relatórios")
    nome_rel = gerador.nome_unico(destino_rel, gerador.limpar_nome(f"Relatório {numero}" + (f" v{versao}" if versao > 1
                                                                                         else "")), [".md"])
    (destino_rel / f"{nome_rel}.md").write_text(
        gerador.relatorio_md(numero, NOME_SISTEMA[sistema], res, arquivos, calc, versao, adendo), encoding="utf-8")
    arquivos.append({"tipo": "relatorio", "rotulo": "Relatório", "nome": f"{nome_rel}.md",
                     "caminho": (destino_rel / f"{nome_rel}.md").relative_to(SAIDA).as_posix()})

    res["_provedor"] = provedor
    if contexto_sessao:
        res["_contexto_sessao"] = contexto_sessao
    res["_sessao"], res["_calculo"], res["_versao"], res["_gerado_em"] = sessao, calc_json, versao, db.agora()
    res["_demonstrativo_separado"] = bool(calc and modo_dem in ("separado", "ambos"))
    gerado = any(a["tipo"].startswith("peca_") for a in arquivos)
    status = "concluido" if gerado else "sem_peca"
    mensagem = "Peça gerada." if gerado else (res.get("motivo_sem_peca") or "Sem peça.")[:300]
    if gerado and not any(a["tipo"] == "peca_pdf" for a in arquivos):
        mensagem = "DOCX gerado; o PDF não (LibreOffice ausente no servidor)."
    db.executar("UPDATE processos SET resultado=?, arquivos=?, versao=?, status=?, mensagem=?, assinatura_gerada=?, "
                "atualizado_em=? WHERE id=?",
                (db.json_texto(res), db.json_texto(arquivos), versao, status, mensagem, assinatura_peca, db.agora(), pid))
    db.executar("INSERT INTO versoes(processo_id, versao, usuario_id, adendo, resultado, arquivos, criado_em) "
                "VALUES(?,?,?,?,?,?,?)", (pid, versao, job.get("usuario_id"), adendo, db.json_texto(res),
                                           db.json_texto(arquivos), db.agora()))
    if job.get("salvar_regra") and adendo:
        # "Usar também nas próximas peças": a IA redige a regra a partir do ajuste e escolhe o escopo. Corre à parte,
        # para não segurar a fila de análises; uma falha não desfaz a peça já gerada.
        threading.Thread(target=_regra_do_ajuste, daemon=True, name=f"regra-{pid}",
                         args=(adendo, (res.get("regra_sugerida") or "").strip(), job.get("usuario_id"), numero, versao)
                         ).start()


def _regra_do_ajuste(adendo, sugerida, usuario_id, numero, versao):
    contexto = "Ajuste pedido pelo usuário ao gerar uma nova versão de peça, marcado para valer nas próximas peças."
    if sugerida:
        contexto += f" Regra sugerida pela análise desse ajuste: {sugerida}"
    try:
        aprendizado.gerar(adendo, usuario_id, f"Gerada pela IA no ajuste do processo {numero} (v{versao})", contexto)
    except Exception:                             # noqa: BLE001 — a peça já foi gerada; a regra fica de fora
        traceback.print_exc()


# ----------------------------------------------------------------- threads
def _trabalhador(fila, funcao, nome):
    while True:
        job = fila.get()
        try:
            funcao(job)
        except Interrompido:
            pass                                  # _cancelado() já gravou a situação (ou um pedido novo responde por ela)
        except analise.Cancelado:
            if JOBS.get(job["id"]) == job.get("pedido"):
                _status(job["id"], "cancelado", "Cancelado.")
        except Exception as e:  # noqa: BLE001
            if not isinstance(e, (sistemas.ErroSistema, analise.ErroAnalise, RuntimeError)):
                traceback.print_exc()
            elif not isinstance(e, sistemas.ErroSistema):
                print(f"Erro no processo {job.get('id')}: {e}", flush=True)
            try:
                if JOBS.get(job["id"]) == job.get("pedido"):
                    _status(job["id"], "erro", mensagem_amigavel(e)[:600])
            except Exception:
                traceback.print_exc()
        finally:
            fila.task_done()


def iniciar():
    global _INICIADO
    with _TRAVA:
        if _INICIADO:
            return
        _INICIADO = True
    recuperar()
    for s in SISTEMAS:
        threading.Thread(target=_trabalhador, args=(FILA_COLETA[s], _coletar, s), daemon=True,
                         name=f"coleta-{s}").start()
    for i in range(db.cfg_int("analises_simultaneas", 2, 1, 6)):
        threading.Thread(target=_trabalhador, args=(FILA_ANALISE, _analisar, f"analise-{i}"), daemon=True,
                         name=f"analise-{i}").start()
