"""Renúncia expressamente solicitada, com uma reserva e um recibo por intimação.

Vale para análises concluídas do Projudi, com ou sem peça. A decisão de renunciar é do usuário, na confirmação."""
import hashlib
import sqlite3
import unicodedata
from collections import defaultdict

from . import db, sistemas
from .projudi_protocolo import ErroPortal, numero_conferido, renunciar_prazo, rubrica_evento

EM_ENVIO = ("preparando", "enviando")
ANALISE_CONCLUIDA = ("concluido", "sem_peca")
INCERTO = "A renúncia pode ter sido registrada. Confira o movimento no Projudi antes de tentar novamente."


class ErroRenuncia(ValueError):
    pass


def normalizar(texto):
    return " ".join(unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().casefold().split())


def chave(ato):
    # Advogado e Sociedade podem listar o mesmo ato. A ciência pode alterar a exibição do prazo.
    campos = [normalizar(rubrica_evento(ato.get("evento") or "")), normalizar(ato.get("data_envio")),
              normalizar(ato.get("parte_juizo"))]
    return hashlib.sha256(db.json_texto(campos).encode()).hexdigest()


def registros(ids):
    grupos = defaultdict(list)
    if ids:
        marcas = ",".join("?" for _ in ids)
        for r in db.todos(f"""SELECT t.*, u.nome AS usuario FROM renuncias_projudi t LEFT JOIN usuarios u
                              ON u.id=t.usuario_id WHERE processo_id IN ({marcas}) ORDER BY t.id DESC""", ids):
            r["ato"] = db.json_carregar(r["ato"], {})
            grupos[r["processo_id"]].append(r)
    return grupos


def renunciadas(con, pid):
    """Chaves das intimações do processo com a renúncia registrada (com protocolo do Projudi)."""
    return {r["chave"] for r in con.execute("SELECT chave FROM renuncias_projudi WHERE processo_id=? AND estado='cumprido'",
                                            (pid,))}


def _bloqueio_do_processo(p, resultado, atos, historico):
    """Motivo que impede qualquer renúncia no processo; None se nada impede."""
    if p["sistema"] != "projudi":
        return "A renúncia está disponível para intimações do Projudi."
    if any(a.get("origem_ato") == "recurso" for a in atos):
        from . import pipeline
        if not pipeline.recurso_projudi_coletavel(p) or any(a.get("situacao") != "cumprimento" for a in atos):
            return "A renúncia de recurso exige ciência registrada no Projudi. Atualize a lista depois."
    estados = {r["estado"] for r in historico}
    if "incerto" in estados:
        return INCERTO
    if estados.intersection(EM_ENVIO):
        return "Já há uma renúncia em andamento neste processo. Aguarde o término para renunciar o próximo prazo."
    if p["status"] not in ANALISE_CONCLUIDA:
        return "A renúncia exige uma análise concluída."
    if not p["versao"] or not p["assinatura"] or p["assinatura_gerada"] != p["assinatura"]:
        return "A intimação mudou desde a análise. Colete e analise novamente."
    if not atos or any(not rubrica_evento(a.get("evento") or "") or not a.get("data_envio") or not a.get("parte_juizo") for a in atos):
        return "A coleta não identificou o ato, a postagem e o destinatário de cada intimação."
    if p["estado_protocolo"] not in (None, "falhou"):
        return "Já existe um protocolo de peça para esta intimação. Confira o histórico."
    return None


def situacao_dos_atos(p, resultado, atos, historico):
    """Para cada intimação, na ordem da lista: chave, estado da renúncia, protocolo e se o prazo pode ser renunciado agora
    (ou o motivo de não poder)."""
    historico = list(historico)
    bloqueio = _bloqueio_do_processo(p, resultado, atos, historico)
    por_ato = {r["chave"]: r for r in historico}
    chaves = [chave(a) for a in atos]
    out = []
    for k in chaves:
        r = por_ato.get(k) or {}
        estado = r.get("estado")
        if estado == "cumprido":
            motivo = "O prazo já foi renunciado."
        elif estado == "incerto":
            motivo = INCERTO
        elif estado in EM_ENVIO:
            motivo = "Renúncia em andamento."
        elif chaves.count(k) > 1:
            motivo = "A Mesa não permite distinguir esta intimação de outra igual no mesmo processo."
        elif not p["presente"] and not r.get("ciencia"):
            motivo = "O processo saiu da lista. Atualize as intimações."
        else:
            motivo = bloqueio
        out.append({"chave": k, "estado": estado, "recibo": r.get("recibo"), "mensagem": r.get("mensagem") or "",
                    "pode": motivo is None, "motivo": motivo or ""})
    return out


def ato_disponivel(p, resultado, atos, historico, alvo):
    """A intimação escolhida, se o prazo dela pode ser renunciado agora. Uma intimação por pedido."""
    for a, s in zip(atos, situacao_dos_atos(p, resultado, atos, historico)):
        if s["chave"] == alvo:
            if not s["pode"]:
                raise ErroRenuncia(s["motivo"])
            return {"chave": alvo, "ato": a}
    raise ErroRenuncia("A intimação escolhida não está mais na lista do Projudi. Atualize as intimações.")


def resumo(p, resultado, atos, historico):
    chaves = {chave(a) for a in atos}
    atuais = [r for r in historico if r["chave"] in chaves]
    recibos = [r["recibo"] for r in atuais if r["recibo"]]
    estados = {r["estado"] for r in atuais}
    estado = next((s for s in ("enviando", "preparando", "incerto", "falhou") if s in estados), None)
    if not estado and recibos:
        estado = "cumprido" if len(recibos) == len(chaves) else "parcial"
    por_ato = situacao_dos_atos(p, resultado, atos, historico)
    mensagem = next((r["mensagem"] for r in atuais if r["estado"] == estado), "")
    renuncia_na_versao = any(r["estado"] == "cumprido" and r["versao"] == p["versao"] for r in historico)
    return {"pode_renunciar": any(s["pode"] for s in por_ato), "estado_renuncia": estado, "mensagem_renuncia": mensagem,
            "recibos_renuncia": recibos, "renuncia_atos": por_ato, "renuncia_na_versao": renuncia_na_versao}


def _pedido(con, pid, alvo, usuario):
    from . import pipeline
    p = con.execute("""SELECT p.*, t.estado AS estado_protocolo FROM processos p LEFT JOIN protocolos_projudi t
                       ON t.processo_id=p.id AND t.assinatura=p.assinatura WHERE p.id=?""", (pid,)).fetchone()
    item = {"id": pid, "numero": p["numero"] if p else None}
    if not p:
        return {**item, "motivo": "Processo não encontrado."}
    if pipeline.origem_somente_lista(p) and not pipeline.recurso_projudi_coletavel(p):
        return {**item, "motivo": "O recurso não tem um link de autos admitido pelo Projudi."}
    if p["bloqueado_por"] not in (None, usuario["id"]):
        return {**item, "motivo": "Outro usuário está trabalhando neste processo."}
    res = pipeline.normalizar_resultado(db.json_carregar(p["resultado"], {}))
    atos = (db.json_carregar(p["dados"], {}) or {}).get("intimacoes") or []
    hist = [dict(r) for r in con.execute(
        "SELECT chave, estado, ciencia, recibo, mensagem FROM renuncias_projudi WHERE processo_id=?", (pid,))]
    try:
        apto = ato_disponivel(p, res, atos, hist, alvo)
        if not pipeline.coleta_confere(p, con):
            raise ErroRenuncia("A coleta utilizada na análise diverge das intimações atuais. Colete e analise novamente.")
    except ErroRenuncia as e:
        return {**item, "motivo": str(e)}
    except (OSError, UnicodeError):
        return {**item, "motivo": "Não foi possível conferir a coleta desta análise."}
    # Abrir uma intimação ainda sem ciência pode levar o Projudi a dar ciência das demais do processo.
    # Se uma renúncia anterior já abriu uma intimação sem ciência, essa ciência conjunta já aconteceu,
    # mesmo que a coleta (anterior à renúncia) ainda mostre as outras como pendentes.
    ja_aberta = any(r["ciencia"] for r in hist)
    excluir = {r["chave"] for r in hist if r["estado"] == "cumprido"}
    excluir.add(alvo)
    outras = [a for a in atos if chave(a) not in excluir]
    sem_ciencia = apto["ato"].get("situacao") != "cumprimento" and not ja_aberta
    tem_peca = p["status"] == "concluido"
    return {**item, "assinatura": p["assinatura"], "versao": p["versao"], "chave": alvo, "ato": apto["ato"],
            "tem_peca": tem_peca,
            "depende_do_cliente": res.get("depende_do_cliente") is True,
            "conferir_cliente": res.get("depende_do_cliente") is True or (
                not tem_peca and res.get("depende_do_cliente") is not False),
            "outras_sem_ciencia": sum(a.get("situacao") != "cumprimento" for a in outras) if sem_ciencia else 0,
            "restantes": len(outras),
            "justificativa": "" if tem_peca else res.get("motivo_sem_peca") or res.get("providencia") or ""}


def previa(pid, alvo, usuario):
    with db.conexao() as con:
        return _pedido(con, pid, alvo, usuario)


def iniciar(item, usuario):
    """Enfileira a renúncia de UM prazo (uma intimação). As demais intimações do processo têm pedidos próprios."""
    pid = item["id"]
    with db.conexao() as con:
        con.execute("BEGIN IMMEDIATE")
        atual = _pedido(con, pid, item["chave"], usuario)
        if "motivo" in atual:
            raise ErroRenuncia(atual["motivo"])
        if item["versao"] != atual["versao"] or item["assinatura"] != atual["assinatura"]:
            raise ErroRenuncia("A análise ou as intimações mudaram. Confira a seleção novamente.")
        if atual["conferir_cliente"] and item.get("confirmar_pendencia_cliente") is not True:
            raise ErroRenuncia("Confira a pendência do cliente e confirme que pode renunciar a este prazo.")
        agora = db.agora()
        msg = "Na fila de renúncia de prazo."
        r = con.execute("""INSERT INTO renuncias_projudi(processo_id,chave,assinatura,versao,ato,usuario_id,
                           status_analise,estado,mensagem,atualizado_em) VALUES(?,?,?,?,?,?,?,'preparando',?,?)
                           ON CONFLICT(processo_id,chave) DO UPDATE SET assinatura=excluded.assinatura,
                           versao=excluded.versao, ato=excluded.ato, usuario_id=excluded.usuario_id,
                           status_analise=excluded.status_analise,
                           estado='preparando', mensagem=excluded.mensagem, atualizado_em=excluded.atualizado_em
                           WHERE estado='falhou' RETURNING id""",
                        (pid, atual["chave"], atual["assinatura"], atual["versao"], db.json_texto(atual["ato"]),
                         usuario["id"], "concluido" if atual["tem_peca"] else "sem_peca", msg, agora)).fetchone()
        if not r:
            raise ErroRenuncia("Esta intimação já tem uma renúncia em andamento ou registrada.")
        con.execute("""UPDATE processos SET status='protocolando', mensagem=?, bloqueado_por=?,
                       bloqueado_em=COALESCE(bloqueado_em,?), atualizado_em=? WHERE id=?""",
                    (msg, usuario["id"], agora, agora, pid))
    try:
        sistemas.navegador("projudi").agendar("renunciar", pid, [r["id"]])
    except Exception:
        _interromper(pid, "Não foi possível iniciar o navegador para a renúncia.")
        raise ErroRenuncia("Não foi possível iniciar o navegador para a renúncia.") from None


def _finalizar_processo(con, pid, status_analise, mensagem):
    con.execute("""UPDATE processos SET status=?, mensagem=?, atualizado_em=? WHERE id=? AND status='protocolando'
                   AND NOT EXISTS (SELECT 1 FROM renuncias_projudi WHERE processo_id=processos.id
                                   AND estado IN ('preparando','enviando'))""",
                (status_analise, mensagem, db.agora(), pid))


def _interromper(pid, motivo):
    with db.conexao() as con:
        con.execute("BEGIN IMMEDIATE")
        registros = con.execute("""SELECT id,estado,ciencia,status_analise FROM renuncias_projudi WHERE processo_id=?
                                   AND estado IN ('preparando','enviando')""", (pid,)).fetchall()
        for r in registros:
            incerto = r["estado"] == "enviando"
            msg = INCERTO if incerto else motivo + (" A ciência pode já ter sido registrada." if r["ciencia"] else "")
            con.execute("UPDATE renuncias_projudi SET estado=?, mensagem=?, atualizado_em=? WHERE id=?",
                        ("incerto" if incerto else "falhou", msg, db.agora(), r["id"]))
        if registros:
            _finalizar_processo(con, pid, registros[0]["status_analise"], motivo)


def recuperar():
    for r in db.todos("SELECT DISTINCT processo_id FROM renuncias_projudi WHERE estado IN ('preparando','enviando')"):
        _interromper(r["processo_id"], "Renúncia interrompida pelo reinício do serviço.")


def _etapa(r, mensagem, ciencia=False, enviando=False):
    with db.conexao() as con:
        con.execute("BEGIN IMMEDIATE")
        p = con.execute("SELECT * FROM processos WHERE id=?", (r["processo_id"],)).fetchone()
        if (p["status"] != "protocolando" or p["assinatura"] != r["assinatura"]
                or p["versao"] != r["versao"] or p["bloqueado_por"] != r["usuario_id"]):
            raise ErroRenuncia("A intimação ou a análise mudou durante o preparo da renúncia.")
        if ciencia:
            # O Projudi pode dar ciência conjunta ao abrir a primeira intimação.
            con.execute("UPDATE renuncias_projudi SET ciencia=1 WHERE processo_id=? AND assinatura=? AND estado='preparando'",
                        (p["id"], r["assinatura"]))
        n = con.execute("UPDATE renuncias_projudi SET mensagem=?, estado=?, atualizado_em=? WHERE id=? AND estado='preparando'",
                        (mensagem, "enviando" if enviando else "preparando", db.agora(), r["id"])).rowcount
        if not n:
            raise ErroRenuncia("A renúncia já foi tratada.")
        con.execute("UPDATE processos SET mensagem=?, atualizado_em=? WHERE id=?", (mensagem, db.agora(), p["id"]))


def _alvo(nav, p, r):
    from . import pipeline
    opcoes = {**pipeline.opcoes_lista("projudi"), "localizarNumero": p["numero"]}
    def localizar(lidas):
        lista = nav._comando({"cmd": "listar", "opcoes": {**opcoes, "jaLidas": lidas}})
        if lista.get("avisos") or lista.get("avisos_guarda"):
            raise ErroRenuncia("A Mesa não retornou a lista completa de intimações.")
        return next((i for i in lista["processos"] if i["numero"] == p["numero"]), None)

    atos = (db.json_carregar(p["dados"], {}) or {}).get("intimacoes") or []
    autorizados = {chave(a) for a in atos}
    pendente = localizar(False)
    pendentes = (pendente or {}).get("intimacoes", [])
    if pendentes and any(a.get("origem_ato") == "recurso" for a in atos):
        raise ErroRenuncia("Ainda há intimação sem ciência no recurso. Nada foi aberto.")
    chaves_pendentes = {chave(a) for a in pendentes}
    if not chaves_pendentes.issubset(autorizados) or len(chaves_pendentes) != len(pendentes):
        raise ErroRenuncia("Há uma nova intimação no Projudi. Atualize a lista e analise novamente.")
    for a in pendentes:
        if chave(a) == r["chave"]:
            return pendente, a, len(pendentes)
    lida = localizar(True)
    atos_lidos = [a for a in (lida or {}).get("intimacoes", []) if chave(a) == r["chave"]]
    if len(atos_lidos) == 1:
        return lida, atos_lidos[0], 0
    raise ErroRenuncia("O prazo selecionado não consta entre as intimações pendentes ou já lidas no Projudi.")


def _registrar_recibo(con, rid, numero, estado):
    if con.execute("SELECT 1 FROM protocolos_projudi WHERE recibo=?", (numero,)).fetchone():
        raise ErroRenuncia("Este protocolo já pertence a outro movimento.")
    try:
        n = con.execute("""UPDATE renuncias_projudi SET estado='cumprido', recibo=?, mensagem='Prazo renunciado.',
                           atualizado_em=? WHERE id=? AND estado=?""", (numero, db.agora(), rid, estado)).rowcount
    except sqlite3.IntegrityError:
        raise ErroRenuncia("Este número de protocolo já foi registrado.") from None
    if not n:
        raise ErroRenuncia("O estado da renúncia mudou. Confira o histórico.")


def executar(nav, pid, ids):
    from . import pipeline
    try:
        for rid in ids:
            r = db.um("SELECT * FROM renuncias_projudi WHERE id=? AND processo_id=? AND estado='preparando'", (rid, pid))
            if not r:
                continue
            def etapa(msg, **opcoes):
                _etapa(r, msg, **opcoes)
            etapa("Localizando o prazo para renúncia na Mesa do Advogado.")
            nav._preparar_protocolo()
            alvo, ato, pendentes = _alvo(nav, pipeline.carregar(pid), r)
            recibo = renunciar_prazo(nav, alvo, ato, pendentes, etapa)
            with db.conexao() as con:
                con.execute("BEGIN IMMEDIATE")
                _registrar_recibo(con, rid, recibo, "enviando")
                _finalizar_processo(con, pid, r["status_analise"], "Prazo renunciado.")
    except (ErroPortal, ErroRenuncia, sistemas.ErroSistema) as e:
        _interromper(pid, str(e))
    except Exception:
        _interromper(pid, "O navegador não concluiu a renúncia no Projudi.")


def conferir(pid, rid, dados, usuario):
    with db.conexao() as con:
        con.execute("BEGIN IMMEDIATE")
        r = con.execute("SELECT usuario_id FROM renuncias_projudi WHERE id=? AND processo_id=? AND estado='incerto'",
                        (rid, pid)).fetchone()
        if not r or (r["usuario_id"] != usuario["id"] and not usuario["admin"]):
            raise ErroRenuncia("Conferência indisponível para esta renúncia.")
        if dados.get("sem_movimento") is True:
            con.execute("UPDATE renuncias_projudi SET estado='falhou', mensagem=?, atualizado_em=? WHERE id=?",
                        ("O usuário conferiu que a renúncia não foi registrada no Projudi.", db.agora(), rid))
        else:
            numero = numero_conferido(dados.get("confirmacao"))
            if not numero:
                raise ErroRenuncia("Informe o número do protocolo ou cole a mensagem de sucesso do Projudi.")
            _registrar_recibo(con, rid, numero, "incerto")
