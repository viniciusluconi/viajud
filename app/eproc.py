"""Reserva de petições intermediárias e registro do evento lançado no eproc."""
import hashlib
import json
import re
import shutil
import sqlite3
import tempfile
import traceback
import unicodedata
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import db, protocolo, sistemas
from .config import DADOS, DIAGNOSTICO, SAIDA, eh_eproc
from . import eproc_portal as portal

Erro = protocolo.ErroProtocolo
INCERTO = "O eproc pode ter recebido a petição. Confira o evento nos autos antes de autorizar outro envio."
INCERTO_RENUNCIA = "O eproc pode ter registrado a renúncia. Confira o evento nos autos antes de tentar novamente."
PASTA = DADOS / "protocolos-eproc"
EVENTOS = ["PETIÇÃO", "PETIÇÃO - JUNTADA DE DOCUMENTO", "PETIÇÃO - EMENDA A INICIAL",
           "EXECUÇÃO/CUMPRIMENTO DE SENTENÇA", "PETIÇÃO - IMPUGNAÇÃO AOS CÁLCULOS",
           "PETIÇÃO - ACEITA PROPOSTA DE ACORDO", "TERMO DE ACORDO", "CONTESTAÇÃO", "RÉPLICA",
           "ALEGAÇÕES FINAIS", "CONTRARRAZÕES", "EMBARGOS DE DECLARAÇÃO", "IMPUGNAÇÃO AO CUMPRIMENTO DE SENTENÇA",
           "PETIÇÃO - PEDIDO DE RECONSIDERAÇÃO", "PETIÇÃO - PEDIDO DE LIMINAR/ANTECIPAÇÃO DE TUTELA",
           "PETIÇÃO - PEDIDO DE ALVARÁ DE HONORÁRIOS", "PETIÇÃO - PEDIDO DE INSERÇÃO DE RESTRIÇÃO NO SERASAJUD",
           "MEMORIAIS", "RECONVENÇÃO", "EXCEÇÃO DE PRÉ-EXECUTIVIDADE", "IMPUGNAÇÃO AOS EMBARGOS",
           "APELAÇÃO", "RECURSO INOMINADO", "AGRAVO INTERNO", "APRESENTAÇÃO DE QUESITOS", "PROPOSTA DE CONCILIAÇÃO",
           "DEFESA PRÉVIA", "EMBARGOS À AÇÃO MONITÓRIA", "PETIÇÃO - SUSPENSÃO POR PARCELAMENTO",
           "PETIÇÃO - PEDIDO DE RETIRADA DE RESTRIÇÃO NO SERASAJUD", "PETIÇÃO - DESINTERESSE NA AUTOCOMPOSIÇÃO (ART. 334 CPC)"]
TIPOS = ["PETIÇÃO", "CÁLCULOS", "COMPROVANTES", "CNPJ", "CONTRATO SOCIAL", "DECLARAÇÃO", "NOTA FISCAL", "EXTRATO",
         "PROCURAÇÃO", "ACORDO", "EMENDA DA INICIAL", "OUTROS"]
SIGILOS = ["Padrão do eproc", "Sem Sigilo (Nível 0)", "Segredo de Justiça (Nível 1)"]
CONSULTA = """SELECT p.*, t.estado AS protocolo_estado,
              EXISTS(SELECT 1 FROM protocolos_eproc h WHERE h.processo_id=p.id AND h.estado='incerto') AS incerto
              FROM processos p LEFT JOIN protocolos_eproc t ON t.processo_id=p.id AND t.assinatura=p.assinatura
              WHERE p.id=?"""


class Documento(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    nome: str = Field(min_length=5, max_length=240)
    tipo: str = Field(min_length=1, max_length=180)
    sigilo: str = Field(min_length=1, max_length=120)
    observacao: str = Field(default="", max_length=240)


class Gerado(Documento):
    sha256: str = Field(pattern="^[0-9a-f]{64}$")


class Substituicao(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(pattern=r"^[0-9]{1,64}$")
    sha256: str = Field(pattern="^[0-9a-f]{64}$")
    nome: str = Field(min_length=1, max_length=255)
    versao: int = Field(gt=0)


class Pedido(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    confirmar: Literal[True]
    assinatura: str
    versao: int
    evento: str
    prazos: list[int]
    gerados: list[Gerado] = Field(min_length=1, max_length=2)
    anexos: list[Documento]
    substituir: list[Substituicao] = Field(default_factory=list)
    conferencia_anexos: Literal["incluidos", "na_peca", "nos_autos"] | None = None


def normal(texto):
    return unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().casefold()


def sugestao(res):
    titulos = [re.sub(r"[-_]+", " ", normal(res.get(k))).strip() for k in ("providencia", "nome_arquivo", "modelo_utilizado")]
    for evento in ("CONTESTAÇÃO", "RÉPLICA", "CONTRARRAZÕES", "EMBARGOS DE DECLARAÇÃO", "ALEGAÇÕES FINAIS",
                   "IMPUGNAÇÃO AO CUMPRIMENTO DE SENTENÇA", "APRESENTAÇÃO DE QUESITOS", "EXCEÇÃO DE PRÉ-EXECUTIVIDADE"):
        ato = normal(evento).replace("-", " ")
        if any(re.match(r"^(?:(?:apresentar|oferecer|opor|protocolar)\s+(?:a |as |os )?|peticao de )?" +
                        re.escape(ato) + r"\b", t) for t in titulos):
            return evento
    titulos = [t for t in titulos if not re.search(r"\b(?:sem|nao (?:requer|pede|solicita)) (?:a )?juntada\b", t)]
    for padrao, evento in ((r"\bimpugna\w* (?:aos? |os? )?calculos\b", "PETIÇÃO - IMPUGNAÇÃO AOS CÁLCULOS"),
                           (r"\bemenda (?:a |da )?(?:peticao )?inicial\b", "PETIÇÃO - EMENDA A INICIAL"),
                           (r"\b(?:juntada|juntar)\b.{0,80}\b(?:document\w*|comprov\w*|declarac\w*|contrato)\b",
                            "PETIÇÃO - JUNTADA DE DOCUMENTO"),
                           (r"\b(?:requerer|iniciar|instaurar|promover|peticao de) (?:o )?cumprimento de sentenca\b",
                            "EXECUÇÃO/CUMPRIMENTO DE SENTENÇA")):
        if any(re.search(padrao, t) for t in titulos):
            return evento
    return "PETIÇÃO"


def _aptos(p, usuario):
    from . import pipeline
    if not p or not eh_eproc(p["sistema"]):
        raise Erro("Selecione um processo do eproc.")
    from .config import ORIGENS_2G
    if p["sistema"] in ORIGENS_2G:
        raise Erro("A origem de 2º grau está disponível somente para listagem.")
    if p["bloqueado_por"] not in (None, usuario["id"]):
        raise Erro("Outro usuário está trabalhando neste processo.")
    if p["incerto"]:
        raise Erro(INCERTO)
    if p["protocolo_estado"] not in (None, "falhou"):
        raise Erro("Já existe protocolo registrado ou em andamento para esta intimação.")
    if p["status"] != "concluido" or not p["presente"]:
        raise Erro("O protocolo exige uma peça pronta em um processo ativo com prazo em aberto.")
    if not p["assinatura"] or p["assinatura"] != p["assinatura_gerada"] or not pipeline.coleta_confere(p):
        raise Erro("As intimações mudaram desde a geração da peça. Confira a coleta e a versão.")
    # Intimação pendente de citação/intimação: o protocolo abre o prazo no eproc ("Abrir Prazo") antes de peticionar.
    return protocolo.documentos(p)


def _pendentes_de_ciencia(p):
    atos = (db.json_carregar(p["dados"], {}) or {}).get("intimacoes") or []
    return [a for a in atos if isinstance(a, dict) and a.get("situacao") == "ciencia"]


def _prazos(p):
    atos = (db.json_carregar(p["dados"], {}) or {}).get("intimacoes") or []
    pacote = Path(p["pasta"]) / "pacote.json" if p["pasta"] else None
    eventos = (json.loads(pacote.read_text()) if pacote and pacote.is_file() else {}).get("eventos", [])
    prazos = []
    for ato in atos:
        # Pendente: o evento da intimação ainda está "AGUARD. ABERTURA" (o prazo abre no protocolo); depois da abertura
        # os autos coletados antes continuam assim até a próxima coleta.
        pendente = ato.get("situacao") == "ciencia"
        status = r"Status:\s*(?:ABERTO\b|AGUARD)" if pendente else r"Status:\s*ABERTO\b"
        candidatos = []
        for e in eventos:
            descricao = e.get("descricao") or ""
            if (e.get("data") == ato.get("data_envio") and ato.get("data_envio") and re.search(status, descricao, re.I)
                    and (pendente or all(ato[k] in descricao for k in ("inicio_prazo", "final_prazo") if ato.get(k)))):
                candidatos.append(e)
        seq = candidatos[0]["seq"] if len(candidatos) == 1 else None
        prazos.append({"seq": seq, "ato": ato.get("evento"), "data": ato.get("data_envio"), "fim": ato.get("final_prazo"),
                       "pendente": pendente})
    return prazos


def _hash(caminho):
    with caminho.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def previa(ids, usuario):
    itens = []
    for pid in dict.fromkeys(ids):
        p = db.um(CONSULTA, (pid,))
        item = {"id": pid, "numero": p["numero"] if p else None}
        try:
            caminhos = _aptos(p, usuario)
            res = db.json_carregar(p["resultado"], {}) or {}
            evento = sugestao(res)
            tipo_peca = "EMENDA DA INICIAL" if evento == "PETIÇÃO - EMENDA A INICIAL" else "PETIÇÃO"
            arquivos = [{"nome": arq.name, "caminho": arq.relative_to(SAIDA).as_posix(),
                         "sha256": _hash(arq), "tipo": tipo_peca if i == 0 else "CÁLCULOS"}
                        for i, arq in enumerate(caminhos)]
            previstos = res.get("documentos_anexar") or []
            item.update(versao=p["versao"], assinatura=p["assinatura"], evento=evento, gerados=arquivos,
                        prazos=_prazos(p), providencia=res.get("providencia") or "", abrir=bool(_pendentes_de_ciencia(p)),
                        previstos=previstos if isinstance(previstos, list) else [str(previstos)])
        except Erro as e:
            item["motivo"] = str(e)
        except (OSError, ValueError):
            item["motivo"] = "Não foi possível ler a coleta ou os PDFs da versão atual."
        itens.append(item)
    return {"itens": itens, "eventos": EVENTOS, "tipos": TIPOS, "sigilos": SIGILOS}


def _versao(p, usuario, pedido):
    caminhos = _aptos(p, usuario)
    if (p["assinatura"], p["versao"]) != (pedido.assinatura, pedido.versao):
        raise Erro("A intimação ou a versão mudou. Abra novamente a conferência.")
    return caminhos


def _ler(nav, numero, assinatura):
    """Lê as duas listas do eproc (pendentes e prazo em aberto), como a atualização da lista do aplicativo."""
    from . import pipeline
    # Sem a lista de pendentes (aviso do coletor), a assinatura de um processo com intimação pendente não confere.
    lista = nav._listar({"incluirPendentes": True})
    alvo = next((a for a in lista["processos"] if a["numero"] == numero), None)
    if not alvo or pipeline.assinatura(alvo["intimacoes"], nav.sistema) != assinatura:
        raise Erro("As intimações no eproc mudaram. Atualize a lista e confira a peça.")
    return alvo, lista.get("pendentes_url")


def _localizar(nav, numero, assinatura):
    return _ler(nav, numero, assinatura)[0]


def _diagnostico_pendentes(html, sufixo="pendentes"):
    DIAGNOSTICO.mkdir(parents=True, exist_ok=True)
    (DIAGNOSTICO / f"eproc_{db.agora().replace('-', '').replace(':', '').replace(' ', '_')}_{sufixo}.html").write_text(
        html, encoding="utf-8")
    for antigo in sorted(DIAGNOSTICO.glob(f"eproc_*_{sufixo}.html"))[:-10]:
        antigo.unlink(missing_ok=True)


def _abrir_pendentes(nav, prot, p, assinatura, etapa, renuncia=False):
    """Abre no eproc o prazo das intimações pendentes deste processo e confere, relendo as listas, que ele abriu."""
    from . import pipeline
    alvo, url_lista = _ler(nav, p["numero"], assinatura)
    if not any(a.get("situacao") == "ciencia" for a in alvo["intimacoes"]):
        return alvo
    if portal.abrir_prazo(nav, url_lista, alvo, etapa, _diagnostico_pendentes,
                          lambda: _marcar_ciencia(prot)) == portal.NAO_APTO:
        if renuncia:
            # Sem prazo aberto, a renúncia vai pelo evento "Ciência, com Renúncia ao Prazo" (eproc_portal.renunciar).
            _marcar_ciencia(prot, 0)
            etapa("O eproc não permite abrir este prazo (DJEN). Renunciando com ciência, num ato só.")
            alvo["prazo_nao_aberto"] = True
            return alvo
        # O eproc não deixa abrir (intimação pelo DJEN: o prazo abre sozinho depois da publicação). A petição antes do
        # início do prazo é tempestiva (CPC, art. 218, § 4º): protocola sem abrir.
        _marcar_ciencia(prot, 0)
        etapa("O eproc não permite abrir este prazo (DJEN). Protocolando a petição sem abrir o prazo.")
        alvo["prazo_nao_aberto"] = True
        return alvo
    etapa("Conferindo no eproc a abertura do prazo.")
    alvo, _ = _ler(nav, p["numero"], assinatura)
    if any(a.get("situacao") == "ciencia" for a in alvo["intimacoes"]):
        _marcar_ciencia(prot, 0)      # a lista do eproc mostra a intimação ainda pendente: o prazo não abriu
        raise Erro("O eproc não abriu o prazo da intimação. Nada foi protocolado. Confira a intimação no eproc.")
    with db.conexao() as con:
        con.execute("BEGIN IMMEDIATE")
        atual = con.execute("SELECT dados, assinatura FROM processos WHERE id=?", (p["id"],)).fetchone()
        dados = db.json_carregar(atual["dados"], {}) or {}
        if atual["assinatura"] == assinatura and isinstance(dados, dict):
            dados["intimacoes"] = pipeline.mesclar_intimacoes(alvo["intimacoes"], dados.get("intimacoes"), nav.sistema)
            con.execute("UPDATE processos SET dados=? WHERE id=?", (db.json_texto(dados), p["id"]))
    return alvo


def _marcar_ciencia(prot, valor=1):
    with db.conexao() as con:
        con.execute("UPDATE protocolos_eproc SET ciencia=?, atualizado_em=? WHERE id=?", (valor, db.agora(), prot))


def _versoes_pendentes(p, pendentes):
    """Identifica pelo nome apresentado e pelos bytes uma cópia preservada deste processo."""
    nomes = {portal.nome_no_eproc(d["nome"]) for d in pendentes}
    if not nomes:
        return {}
    versoes = [p, *db.todos("SELECT versao,arquivos FROM versoes WHERE processo_id=? AND versao<? ORDER BY versao DESC",
                            (p["id"], p["versao"]))]
    catalogo = {}
    for v in versoes:
        for a in db.json_carregar(v["arquivos"], []) or []:
            nome = portal.nome_no_eproc(a["nome"])
            if a["tipo"] not in ("peca_pdf", "calculo_pdf") or nome not in nomes:
                continue
            caminho = (SAIDA / a["caminho"]).resolve()
            if SAIDA in caminho.parents and caminho.name == a["nome"] and caminho.is_file():
                catalogo.setdefault((nome, _hash(caminho)), v["versao"])
    return {d["id"]: catalogo.get((portal.nome_no_eproc(d["nome"]), d["sha256"])) for d in pendentes}


def _validar_substituicoes(p, substituir):
    versoes = _versoes_pendentes(p, substituir)
    if len(versoes) != len(substituir) or any(versoes[d["id"]] != d["versao"] or d["versao"] >= p["versao"] for d in substituir):
        raise Erro("O PDF pendente não corresponde à versão anterior preservada nestes autos. Confira a seleção.")


def opcoes(pid, usuario, pedido):
    p = db.um(CONSULTA, (pid,))
    _versao(p, usuario, pedido)
    if pedido.evento not in EVENTOS:
        raise Erro("Selecione um evento de peticionamento.")
    try:
        resultado = sistemas.navegador(p["sistema"]).executar("opcoes_peticao", p["numero"], p["assinatura"], pedido.evento,
                                                         _prazos(p), timeout=300)
        pendentes = resultado["pendentes"]
        versoes = _versoes_pendentes(p, pendentes)
        for d in pendentes:
            d["versao"] = versoes[d["id"]]
        return resultado
    except (sistemas.ErroSistema, portal.ErroPortal, Erro) as exc:
        raise Erro(str(exc) if "://" not in str(exc) else "Confira o acesso ao eproc em Configurações.") from None
    except Exception:
        raise Erro("O eproc não retornou as opções deste processo. Confira o acesso e tente novamente.") from None


def _alvo_guardado(sistema, numero, assinatura):
    """O processo como ficou na última leitura da lista (com o link de abertura), se a intimação ainda for a mesma."""
    r = db.um("SELECT dados, assinatura FROM processos WHERE sistema=? AND numero=?", (sistema, numero))
    dados = db.json_carregar(r["dados"], {}) if r else {}
    if not r or r["assinatura"] != assinatura or not isinstance(dados, dict) or not dados.get("url"):
        return None
    return {"numero": numero, "url": dados["url"], "intimacoes": dados.get("intimacoes") or []}


def consultar_opcoes(nav, numero, assinatura, evento, prazos):
    """Só leitura: os eventos, prazos, tipos e sigilos do formulário. Abre o processo pelo link guardado na última
    leitura da lista, sem reler as listas do tribunal (o que levava mais de um minuto). Se o link não valer mais (sessão
    nova), relê as listas. O envio do protocolo confere as listas de novo antes de peticionar."""
    try:
        resultado = None
        alvo = _alvo_guardado(nav.sistema, numero, assinatura)
        if alvo:
            try:
                resultado = portal.opcoes(nav, alvo, evento, prazos)
            except (portal.ErroPortal, portal.ErroNavegador):
                resultado = None
        if resultado is None:
            resultado = portal.opcoes(nav, _localizar(nav, numero, assinatura), evento, prazos)
    except portal.ErroNavegador:
        raise sistemas.ErroSistema("O eproc não carregou os campos do evento. Confira a sessão e consulte novamente.") from None
    resultado["eventos"] = [e for e in EVENTOS if e in resultado["eventos"]]
    return resultado


def _guardar(pasta, pedido, caminhos, uploads):
    if [a.name for a in caminhos] != [d.nome for d in pedido.gerados]:
        raise Erro("Os PDFs gerados mudaram. Abra novamente a conferência.")
    if [u.filename for u in uploads] != [a.nome for a in pedido.anexos]:
        raise Erro("A lista de anexos recebida diverge da seleção.")
    documentos = [*pedido.gerados, *pedido.anexos]
    nomes = [d.nome for d in documentos]
    if (len({n.casefold() for n in nomes}) != len(nomes)
            or any(not re.fullmatch(r"[^/\\\x00-\x1f\x7f]+[.]pdf", n, re.I) or n != n.strip() or len(n.encode()) > 255 for n in nomes)):
        raise Erro("Use PDFs com nomes distintos e sem barras ou caracteres de controle.")
    saida = []
    for i, d in enumerate(documentos):
        destino = pasta / d.nome
        if not d.tipo.strip() or not d.sigilo.strip():
            raise Erro("Confira o tipo e o sigilo de cada PDF.")
        if re.match(r"outros\b", d.tipo.strip(), re.I) and not d.observacao.strip():
            raise Erro("Descreva o documento classificado como OUTROS.")
        # Anexo do computador: sempre OUTROS, com a descrição digitada.
        if i >= len(caminhos) and not re.match(r"outros\b", d.tipo.strip(), re.I):
            raise Erro("Os documentos adicionados do computador vão com o tipo OUTROS e a descrição.")
        if i < len(caminhos):
            shutil.copyfile(caminhos[i], destino)
        else:
            with destino.open("xb") as f:
                shutil.copyfileobj(uploads[i - len(caminhos)].file, f)
        with destino.open("rb") as f:
            if f.read(5) != b"%PDF-":
                raise Erro("Um dos anexos não contém um PDF válido.")
        sha = _hash(destino)
        if i < len(caminhos) and sha != d.sha256:
            raise Erro("O conteúdo do PDF mudou. Confira a nova versão antes de protocolar.")
        saida.append({"nome": d.nome, "tipo": d.tipo.strip(), "sigilo": d.sigilo, "observacao": d.observacao.strip(),
                      "sha256": sha, "bytes": destino.stat().st_size})
    return saida


def iniciar(pid, json_pedido, uploads, usuario):
    try:
        pedido = Pedido.model_validate_json(json_pedido)
    except (TypeError, ValidationError, ValueError):
        raise Erro("Revise o evento, os prazos e os documentos e confirme o protocolo.") from None
    if pedido.evento not in EVENTOS:
        raise Erro("Selecione um evento de peticionamento disponível.")
    p = db.um(CONSULTA, (pid,))
    caminhos = _versao(p, usuario, pedido)
    substituir = [s.model_dump() for s in pedido.substituir]
    _validar_substituicoes(p, substituir)
    if (db.json_carregar(p["resultado"], {}) or {}).get("documentos_anexar"):
        if not pedido.conferencia_anexos or (pedido.conferencia_anexos == "incluidos" and len(caminhos) + len(uploads) < 2):
            raise Erro("Confira como os documentos indicados na peça serão apresentados.")
    prazos = _prazos(p)
    selecionados = [a for a in prazos if a["seq"] in pedido.prazos]
    if sorted(pedido.prazos) != sorted({a["seq"] for a in selecionados}) or len(selecionados) != len(pedido.prazos):
        raise Erro("Um prazo selecionado não corresponde a uma única intimação desta versão.")
    PASTA.mkdir(mode=0o700, parents=True, exist_ok=True)
    pasta = Path(tempfile.mkdtemp(dir=PASTA))
    anterior = None
    try:
        docs = _guardar(pasta, pedido, caminhos, uploads)
        if substituir:
            (pasta / "substituicoes.json").write_text(db.json_texto(substituir), encoding="utf-8")
        msg = "Aguardando o navegador para peticionar no eproc."
        with db.conexao() as con:
            con.execute("BEGIN IMMEDIATE")
            p = con.execute(CONSULTA, (pid,)).fetchone()
            _versao(p, usuario, pedido)
            antigo = con.execute("SELECT pasta FROM protocolos_eproc WHERE processo_id=? AND assinatura=?",
                                 (pid, p["assinatura"])).fetchone()
            anterior = antigo["pasta"] if antigo else None
            agora = db.agora()
            prot = con.execute("""INSERT INTO protocolos_eproc(processo_id,assinatura,versao,usuario_id,evento,prazos,
                documentos,pasta,estado,mensagem,atualizado_em) VALUES(?,?,?,?,?,?,?,?,'preparando',?,?)
                ON CONFLICT(processo_id,assinatura) DO UPDATE SET versao=excluded.versao,usuario_id=excluded.usuario_id,
                evento=excluded.evento,prazos=excluded.prazos,documentos=excluded.documentos,pasta=excluded.pasta,
                estado='preparando',mensagem=excluded.mensagem,atualizado_em=excluded.atualizado_em,
                renuncia=0,status_analise=NULL RETURNING id""",
                (pid, pedido.assinatura, pedido.versao, usuario["id"], pedido.evento, db.json_texto(selecionados),
                 db.json_texto(docs), pasta.name, msg, agora)).fetchone()["id"]
            con.execute("UPDATE processos SET status='protocolando',mensagem=?,bloqueado_por=?,"
                        "bloqueado_em=COALESCE(bloqueado_em,?),atualizado_em=? WHERE id=?",
                        (msg, usuario["id"], agora, agora, pid))
    except BaseException:
        shutil.rmtree(pasta, ignore_errors=True)
        raise
    if anterior:
        shutil.rmtree(PASTA / anterior, ignore_errors=True)
    try:
        sistemas.navegador(p["sistema"]).agendar("protocolar", prot)      # o navegador do tribunal do processo
    except Exception:
        _falha(prot, "Não foi possível iniciar o navegador do eproc.")
        raise Erro("Não foi possível iniciar o navegador do eproc.") from None
    return {"ok": True, "id": prot}


def _etapa(prot, mensagem, enviando=False):
    with db.conexao() as con:
        con.execute("BEGIN IMMEDIATE")
        r = con.execute("""SELECT p.id FROM processos p JOIN protocolos_eproc t ON t.processo_id=p.id WHERE t.id=?
            AND t.estado='preparando' AND p.status='protocolando' AND p.assinatura=t.assinatura
            AND p.assinatura_gerada=t.assinatura AND p.versao=t.versao AND p.bloqueado_por=t.usuario_id
            AND p.presente=1""", (prot,)).fetchone()
        if not r:
            raise Erro("O processo ou a versão da petição mudou durante o preparo.")
        con.execute("UPDATE protocolos_eproc SET estado=?,mensagem=?,atualizado_em=? WHERE id=?",
                    ("enviando" if enviando else "preparando", mensagem, db.agora(), prot))
        con.execute("UPDATE processos SET mensagem=?,atualizado_em=? WHERE id=?", (mensagem, db.agora(), r["id"]))


def _encerrar(con, r, estado, mensagem, recibo=None):
    con.execute("UPDATE protocolos_eproc SET estado=?,mensagem=?,recibo=?,atualizado_em=? WHERE id=?",
                (estado, mensagem, recibo, db.agora(), r["id"]))
    if r["estado"] != "incerto":
        # A renúncia devolve a situação da análise (com ou sem peça); a petição, a da peça pronta.
        con.execute("UPDATE processos SET status=?,mensagem=?,atualizado_em=? WHERE id=? AND status='protocolando'",
                    (r["status_analise"] or "concluido", mensagem, db.agora(), r["processo_id"]))


def _falha(prot, mensagem):
    with db.conexao() as con:
        con.execute("BEGIN IMMEDIATE")
        r = con.execute("SELECT * FROM protocolos_eproc WHERE id=?", (prot,)).fetchone()
        if r and r["estado"] == "preparando":
            if r["ciencia"]:
                mensagem = f"{mensagem} O prazo já foi aberto no eproc e está correndo."
            _encerrar(con, r, "falhou", mensagem)
        elif r and r["estado"] == "enviando":
            # Guarda o motivo real (sem endereços, que levam o token da sessão) para orientar a conferência.
            detalhe = re.sub(r"https?://\S+", "", str(mensagem or "")).strip()[:200]
            incerto = INCERTO_RENUNCIA if r["renuncia"] else INCERTO
            _encerrar(con, r, "incerto", f"{incerto} Detalhe: {detalhe}" if detalhe else incerto)


def recuperar():
    for r in db.todos("SELECT id FROM protocolos_eproc WHERE estado IN ('preparando','enviando')"):
        _falha(r["id"], "O preparo foi interrompido pelo reinício do aplicativo.")


def executar(nav, prot):
    from . import pipeline
    r = db.um("SELECT * FROM protocolos_eproc WHERE id=?", (prot,))
    if not r or r["estado"] != "preparando":
        return
    if r["renuncia"]:
        from . import eproc_renuncia
        return eproc_renuncia.executar(nav, r)
    def etapa(msg, enviando=False):
        _etapa(prot, msg, enviando)
    try:
        p = pipeline.carregar(r["processo_id"])
        documentos = json.loads(r["documentos"])
        pasta = PASTA / r["pasta"]
        if any(_hash(pasta / d["nome"]) != d["sha256"] for d in documentos):
            raise Erro("Os PDFs guardados divergem dos arquivos confirmados.")
        manifesto = pasta / "substituicoes.json"
        substituir = json.loads(manifesto.read_text(encoding="utf-8")) if manifesto.is_file() else []
        _validar_substituicoes(p, substituir)
        etapa("Localizando o processo nas listas de intimações do eproc.")
        alvo = _abrir_pendentes(nav, prot, p, r["assinatura"], etapa)
        prazos = json.loads(r["prazos"])
        nao_aberto = alvo.pop("prazo_nao_aberto", False)
        if nao_aberto:
            prazos = [{**a, "opcional": True} if a.get("pendente") else a for a in prazos]
        seq = portal.peticionar(nav, alvo, r["evento"], prazos, documentos, pasta, etapa, substituir)
        mensagem = "Petição protocolada no eproc."
        if nao_aberto:
            mensagem += " O eproc não permitiu abrir o prazo antes (intimação pelo DJEN: ele abre sozinho depois da publicação)."
        with db.conexao() as con:
            atual = con.execute("SELECT * FROM protocolos_eproc WHERE id=? AND estado='enviando'", (prot,)).fetchone()
            if atual:
                _encerrar(con, atual, "cumprido", mensagem, f"Evento {seq}")
    except (Erro, portal.ErroPortal, sistemas.ErroSistema) as e:
        _falha(prot, str(e)[:500] if "://" not in str(e) else "O eproc não conseguiu concluir a operação.")
    except Exception:
        traceback.print_exc()
        atual = db.um("SELECT mensagem FROM protocolos_eproc WHERE id=?", (prot,))
        _falha(prot, "Falha no protocolo. " + atual["mensagem"])


def historico(pid):
    linhas = db.todos("""SELECT t.id,t.assinatura,t.versao,t.evento,t.prazos,t.documentos,t.estado,t.ciencia,t.recibo,t.renuncia,
        t.mensagem,t.atualizado_em,t.usuario_id,u.nome AS usuario FROM protocolos_eproc t
        LEFT JOIN usuarios u ON u.id=t.usuario_id WHERE processo_id=? ORDER BY t.id DESC""", (pid,))
    for t in linhas:
        t["prazos"] = json.loads(t["prazos"])
        t["documentos"] = json.loads(t["documentos"])
    return linhas


def conferir(pid, prot, dados, usuario):
    with db.conexao() as con:
        con.execute("BEGIN IMMEDIATE")
        r = con.execute("SELECT * FROM protocolos_eproc WHERE id=? AND processo_id=? AND estado='incerto'", (prot, pid)).fetchone()
        if not r or usuario["id"] != r["usuario_id"] and not usuario["admin"]:
            raise Erro("Conferência indisponível para este protocolo.")
        ato = "a renúncia" if r["renuncia"] else "a petição"
        if dados.get("sem_movimento") is True:
            _encerrar(con, r, "falhou", f"O usuário conferiu nos autos que {ato} não foi " +
                      ("registrada." if r["renuncia"] else "protocolada."))
            return
        seq = re.fullmatch(r"(?:Evento\s+)?([1-9]\d{0,8})", str(dados.get("confirmacao", "")).strip(), re.I)
        if not seq:
            raise Erro(f"Informe o número do evento d{ato} conferida nos autos.")
        try:
            _encerrar(con, r, "cumprido", "Evento conferido nos autos pelo usuário.", "Evento " + seq[1])
        except sqlite3.IntegrityError:
            raise Erro("Este evento já foi registrado neste processo.") from None
