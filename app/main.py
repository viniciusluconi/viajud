"""Servidor web do Viajud (FastAPI). Rode com: uvicorn app.main:app --host 127.0.0.1 --port 8765"""
import json
import tempfile
import secrets
import threading
import time
import zipfile
import traceback
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import Body, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictBool
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from . import VERSAO, agenda, analise, aprendizado, auth, busca, calculo, certificado, chat, codex, cripto, db, gerador
from . import indices
from . import anexos_protocolo, capa, eproc, eproc_renuncia, horario, modelos_ia, openai_ia, pipeline, protocolo, renuncia, roteador, sistemas
from .config import DIAGNOSTICO, SAIDA, SISTEMAS, SISTEMAS_EPROC, TRABALHO, TRIBUNAL, WEB, eh_eproc, origens_da_mesa

class RespostaJSON(JSONResponse):
    def render(self, content):
        return super().render(horario.horarios_da_resposta(content))


app = FastAPI(default_response_class=RespostaJSON, title="Viajud", version=VERSAO, docs_url=None, redoc_url=None, openapi_url=None)

PADROES = {
    "provedor_ia": "claude", "codex_modelo": "", "openai_modelo": openai_ia.MODELO_API,
    "claude_esforco": "", "codex_esforco": "", "openai_esforco": "",     # "" = nível padrão do modelo
    "claude_modo": "assinatura", "claude_modelo": "opus", "pesquisa_web": "0", "claude_timeout_min": "25",
    "claude_roteamento": "1",            # escolha automática do modelo por tarefa (roteador.py); "0" usa o modelo fixo
    "max_docs": "20", "max_chars_documento": "40000", "tentativas_gerador": "2", "analises_simultaneas": "2",
    "coleta_modo": "exportacao", "max_chars_pacote": "200000", "ocr_ativo": "1", "ocr_max_paginas": "300",
    "projudi_sociedade": "1", "indice_padrao": "ipca15", "metodo_correcao": "pro_rata",
    "demonstrativo_modo": "ambos", "usar_json_schema": "1",
    "chat_simultaneos": "2", "chat_timeout_min": "10",       # chat de IA: respostas ao mesmo tempo e tempo limite
    "chat_consultas_hora": "30",                             # consultas do chat ao tribunal, por hora e por sistema
    # Atualização automática das listas de intimações (agenda.py): intervalo em minutos (0 desliga) e horário.
    "lista_auto_min": str(agenda.PADRAO_MIN), "lista_auto_inicio": agenda.INICIO_PADRAO, "lista_auto_fim": agenda.FIM_PADRAO,
}
# Por sistema (Projudi e o eproc de cada tribunal): endereço de login e usuário, senha e chave TOTP.
CONFIG_EDITAVEL = set(PADROES) | {"claude_caminho"} | {f"{s}_url_login" for s in SISTEMAS}
SEGREDOS = ({f"{s}_{c}" for s in SISTEMAS for c in ("usuario", "senha", "totp")}
            | {"claude_token", "claude_api_key", "openai_api_key"})


def _sistema_da_chave(chave):
    """O sistema de uma chave de configuração ("eproc_tjsc_senha" é do eproc_tjsc, não do "eproc"):
    o prefixo de sistema mais longo que casa."""
    return max((s for s in SISTEMAS if chave.startswith(s + "_")), key=len, default=None)
_FALHAS = {}


@app.on_event("startup")
def _inicio():
    horario.configurar_processo()
    db.iniciar()
    pipeline.migrar_assinaturas_eproc()
    try:
        capa.preencher_existentes()          # classe e juízo dos processos coletados antes (uma vez por processo)
    except Exception:  # noqa: BLE001 - só a exibição depende disso
        traceback.print_exc()
    for k, v in PADROES.items():
        if db.cfg_ler(k) is None:
            db.cfg_gravar(k, v)
    aprendizado.montar_claude_md()
    pipeline.iniciar()
    agenda.iniciar()
    indices.iniciar_atualizacao_automatica()
    busca.sincronizar_em_segundo_plano()          # índice da busca do chat: indexa o que mudou desde a última vez


@app.middleware("http")
async def _seguranca(request: Request, call_next):
    if request.url.path.startswith("/api/") and request.method in ("POST", "PATCH", "PUT", "DELETE"):
        if request.headers.get("x-viajud") != "1":
            return JSONResponse({"detail": "Requisição recusada."}, status_code=403)
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "SAMEORIGIN"
    resp.headers["Referrer-Policy"] = "same-origin"
    if request.url.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


def usuario(request: Request):
    return auth.exigir_usuario(request)


def admin(request: Request):
    return auth.exigir_admin(request)


def _cookie(resp: Response, request: Request, token):
    resp.set_cookie(auth.COOKIE, token, max_age=auth.DURACAO_DIAS * 86400, httponly=True, samesite="lax",
                    secure=request.url.scheme == "https", path="/")


def _corpo(dados, campo, padrao=None):
    v = (dados or {}).get(campo, padrao)
    return v.strip() if isinstance(v, str) else v


def _recusa(e):
    raise HTTPException(400, str(e))


# --------------------------------------------------------------------- acesso
@app.get("/api/estado-inicial")
def estado_inicial(request: Request):
    u = auth.usuario_da_requisicao(request)
    if u:
        auth.registrar_acesso(u["id"])          # cada abertura do aplicativo conta como acesso
    return {"tem_usuario": auth.existe_usuario(), "usuario": u, "versao": VERSAO}


@app.post("/api/setup")
def setup(request: Request, dados: dict):
    if auth.existe_usuario():
        raise HTTPException(400, "O primeiro usuário já foi criado. Faça login.")
    uid = auth.criar_usuario(_corpo(dados, "nome"), _corpo(dados, "login"), dados.get("senha") or "", admin=True)
    resp = JSONResponse({"ok": True})
    _cookie(resp, request, auth.criar_sessao(uid))
    return resp


@app.post("/api/login")
def login(request: Request, dados: dict):
    ip = request.client.host if request.client else "?"
    agora = time.time()
    falhas = [t for t in _FALHAS.get(ip, []) if agora - t < 900]
    if len(falhas) >= 10:
        raise HTTPException(429, "Muitas tentativas. Aguarde alguns minutos.")
    u = db.um("SELECT * FROM usuarios WHERE login=?", (_corpo(dados, "login") or "",))
    if not u or not auth.conferir_senha(dados.get("senha") or "", u["senha_hash"]):
        _FALHAS[ip] = falhas + [agora]
        raise HTTPException(401, "Usuário ou senha incorretos.")
    _FALHAS.pop(ip, None)
    if not u["ativo"]:
        raise HTTPException(403, "Seu acesso foi desativado. Fale com o administrador do escritório.")
    auth.registrar_acesso(u["id"])
    resp = JSONResponse({"ok": True})
    _cookie(resp, request, auth.criar_sessao(u["id"]))
    return resp


@app.post("/api/logout")
def logout(request: Request):
    token = request.cookies.get(auth.COOKIE)
    if token:
        auth.encerrar_sessao(token)
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(auth.COOKIE, path="/")
    return resp


@app.post("/api/senha")
def trocar_senha(request: Request, dados: dict, u=Depends(usuario)):
    atual = db.um("SELECT senha_hash FROM usuarios WHERE id=?", (u["id"],))
    if not auth.conferir_senha(dados.get("atual") or "", atual["senha_hash"]):
        raise HTTPException(400, "Senha atual incorreta.")
    nova = auth.validar_senha(dados.get("nova") or "")
    db.executar("UPDATE usuarios SET senha_hash=? WHERE id=?", (auth.hash_senha(nova), u["id"]))
    # Quem souber a senha antiga perde o acesso que já tinha aberto em outro aparelho.
    return {"ok": True, "sessoes_encerradas": auth.encerrar_sessoes(u["id"], exceto=request.cookies.get(auth.COOKIE))}


# ---------------------------------------------------------------------- perfil
def _perfil(uid):
    r = db.um("SELECT id, nome, login, admin, criado_em, ultimo_acesso, chat_respostas FROM usuarios WHERE id=?",
              (uid,))
    return {**r, "admin": bool(r["admin"]), "sessoes": auth.sessoes_abertas(uid)}


@app.get("/api/perfil")
def ver_perfil(u=Depends(usuario)):
    return _perfil(u["id"])


@app.patch("/api/perfil")
def alterar_perfil(dados: dict, u=Depends(usuario)):
    valores = {}
    if "nome" in dados:
        valores["nome"] = auth.validar_nome(dados["nome"])
    if "login" in dados and str(dados["login"] or "").strip() != u["login"]:
        valores["login"] = auth.validar_login(dados["login"], ignorar_id=u["id"])
    if "chat_respostas" in dados:            # tamanho das respostas do chat (Concisa, Equilibrada ou Detalhada)
        if not isinstance(dados["chat_respostas"], str) or dados["chat_respostas"] not in chat.TAMANHOS:
            raise HTTPException(400, "Tamanho de resposta inválido.")
        valores["chat_respostas"] = dados["chat_respostas"]
    if valores:
        db.executar(f"UPDATE usuarios SET {', '.join(k + '=?' for k in valores)} WHERE id=?", (*valores.values(), u["id"]))
    return _perfil(u["id"])


@app.post("/api/perfil/sessoes/encerrar")
def encerrar_outras_sessoes(request: Request, u=Depends(usuario)):
    return {"encerradas": auth.encerrar_sessoes(u["id"], exceto=request.cookies.get(auth.COOKIE))}


# ---------------------------------------------------------------------- equipe
@app.get("/api/usuarios")
def usuarios(u=Depends(admin)):
    historico = " OR ".join(f"EXISTS(SELECT 1 FROM {t} WHERE usuario_id=u.id)" for t in auth.HISTORICO)
    lista = db.todos(f"""SELECT u.id, u.nome, u.login, u.admin, u.ativo, u.criado_em, u.ultimo_acesso,
                         ({historico}) AS historico FROM usuarios u ORDER BY u.ativo DESC, u.nome COLLATE NOCASE""")
    for x in lista:
        historico_registrado = bool(x.pop("historico"))
        x.update(admin=bool(x["admin"]), ativo=bool(x["ativo"]), eu=x["id"] == u["id"],
                 pode_excluir=x["id"] != u["id"] and not historico_registrado)
    return lista


@app.post("/api/usuarios")
def criar_usuario(dados: dict, u=Depends(admin)):
    uid = auth.criar_usuario(_corpo(dados, "nome"), _corpo(dados, "login"), dados.get("senha") or "",
                             admin=bool(dados.get("admin")))
    return {"ok": True, "id": uid}


def _liberar_processos(uid):
    db.executar("UPDATE processos SET bloqueado_por=NULL, bloqueado_em=NULL WHERE bloqueado_por=?", (uid,))


@app.patch("/api/usuarios/{uid}")
def alterar_usuario(uid: int, dados: dict, u=Depends(admin)):
    alvo = db.um("SELECT * FROM usuarios WHERE id=?", (uid,))
    if not alvo:
        raise HTTPException(404, "Usuário não encontrado.")
    valores = {}
    if "nome" in dados:
        valores["nome"] = auth.validar_nome(dados["nome"])
    if "login" in dados and str(dados["login"] or "").strip() != alvo["login"]:
        valores["login"] = auth.validar_login(dados["login"], ignorar_id=uid)
    if "admin" in dados:
        if uid == u["id"] and not dados["admin"]:
            raise HTTPException(400, "Você não pode remover o seu próprio acesso de administrador.")
        valores["admin"] = 1 if dados["admin"] else 0
    if "ativo" in dados:
        if uid == u["id"] and not dados["ativo"]:
            raise HTTPException(400, "Você não pode desativar o seu próprio acesso.")
        valores["ativo"] = 1 if dados["ativo"] else 0
    if dados.get("senha"):
        valores["senha_hash"] = auth.hash_senha(auth.validar_senha(dados["senha"]))
    if valores:
        db.executar(f"UPDATE usuarios SET {', '.join(k + '=?' for k in valores)} WHERE id=?", (*valores.values(), uid))
    if "senha_hash" in valores or valores.get("ativo") == 0:
        auth.encerrar_sessoes(uid)          # nova senha ou acesso desativado: sai de todos os aparelhos
    if valores.get("ativo") == 0:
        _liberar_processos(uid)
    return {"ok": True}


@app.delete("/api/usuarios/{uid}")
def excluir_usuario(uid: int, u=Depends(admin)):
    if uid == u["id"]:
        raise HTTPException(400, "Você não pode excluir o seu próprio usuário.")
    alvo = db.um("SELECT nome FROM usuarios WHERE id=?", (uid,))
    if not alvo:
        raise HTTPException(404, "Usuário não encontrado.")
    if auth.tem_historico(uid):
        raise HTTPException(400, f"{alvo['nome']} já tem peças, protocolos ou renúncias registrados. "
                                 "Desative o acesso para manter o histórico.")
    _liberar_processos(uid)
    auth.encerrar_sessoes(uid)
    db.executar("DELETE FROM usuarios WHERE id=?", (uid,))
    return {"ok": True}


# ------------------------------------------------------------------------ fila
@app.get("/api/fila")
def fila(sistema: str = "projudi", u=Depends(usuario)):
    # "todas": as listas de todos os sistemas juntas (menu Intimações › Todas). Cada item traz o próprio sistema.
    if sistema == "todas":
        itens = [i for s in SISTEMAS for i in pipeline.listar_fila(s)]
    elif sistema in SISTEMAS:
        itens = [i for origem in origens_da_mesa(sistema) for i in pipeline.listar_fila(origem)]
    else:
        raise HTTPException(400, "Sistema desconhecido.")
    return {"itens": itens, "listas": _estado_listas(), "eu": u}


def _estado_listas():
    listas = pipeline.estado_listas()
    for s in SISTEMAS:
        listas[s]["auto"] = agenda.estado(s)
    return listas


@app.post("/api/fila/atualizar")
def atualizar_fila(dados: dict, u=Depends(usuario)):
    """Relê as listas no tribunal. `automatico`: pedido da própria tela (app aberto, aba de volta, página fechada ou
    recarregada) — só lê o que não acabou de ser lido e nunca com o login suspenso (agenda.pedir)."""
    alvo = [s for s in (dados.get("sistemas") or SISTEMAS) if s in SISTEMAS]
    if dados.get("automatico"):
        motivos = {s: agenda.pedir(s) for s in alvo if sistemas.configurado(s)}
        return {"ok": True, "iniciados": [s for s, m in motivos.items() if m == "iniciada"], "motivos": motivos}
    iniciados = []
    for s in alvo:
        if not sistemas.configurado(s):
            continue
        if pipeline.atualizar_lista(s):
            iniciados.append(s)
    if not iniciados and not any(sistemas.configurado(s) for s in alvo):
        raise HTTPException(400, "Cadastre o usuário e a senha dos sistemas em Configurações.")
    return {"ok": True, "iniciados": iniciados}


@app.post("/api/processar")
def processar(dados: dict, u=Depends(usuario)):
    ids = [int(i) for i in dados.get("ids") or []]
    if not ids:
        raise HTTPException(400, "Selecione ao menos um processo.")
    try:
        return pipeline.processar(ids, dados.get("modo") or "gerar", u, orientacao=dados.get("orientacao"))
    except pipeline.Recusado as e:
        _recusa(e)


@app.get("/api/processos/{pid}")
def processo(pid: int, u=Depends(usuario)):
    d = pipeline.detalhe(pid)
    if not d:
        raise HTTPException(404, "Processo não encontrado.")
    return d


@app.get("/api/processos/{pid}/documentos/{nome}")
def documento_coletado(pid: int, nome: str, u=Depends(usuario)):
    """Documento separado dos autos (Projudi ou eproc), só se constar do pacote do próprio processo."""
    r = db.um("SELECT pasta FROM processos WHERE id=?", (pid,))
    if r and r["pasta"]:
        pasta = Path(r["pasta"]).resolve()
        alvo = (pasta / "documentos" / nome).resolve()
        if (TRABALHO in pasta.parents and alvo.parent == pasta / "documentos" and alvo.is_file()
                and alvo.suffix in (".pdf", ".txt") and (pasta / "pacote.json").is_file()):
            pacote = db.json_carregar((pasta / "pacote.json").read_text(encoding="utf-8"), {}) or {}
            if any(nome == (d.get("arquivo") or d.get("txt")) for d in pacote.get("documentos") or []):
                tipo = "application/pdf" if alvo.suffix == ".pdf" else "text/plain"
                return FileResponse(alvo, media_type=tipo, filename=nome, content_disposition_type="inline")
    raise HTTPException(404, "Documento coletado não encontrado.")


def _acao(funcao, *args):
    try:
        funcao(*args)
        return {"ok": True}
    except pipeline.Recusado as e:
        _recusa(e)


@app.post("/api/processos/{pid}/orientacao")
def orientacao(pid: int, dados: dict, u=Depends(usuario)):
    return _acao(pipeline.salvar_orientacao, pid, u, dados.get("texto") or "")


@app.post("/api/processos/{pid}/ajustar")
def ajustar(pid: int, dados: dict, u=Depends(usuario)):
    adendo = (dados.get("adendo") or "").strip()
    if len(adendo) < 3:
        raise HTTPException(400, "Descreva o ajuste desejado.")
    modo = "gerar" if dados.get("recoletar") else "ajustar"
    try:
        return pipeline.processar([pid], modo, u, adendo=adendo, salvar_regra=bool(dados.get("salvar_regra")))
    except pipeline.Recusado as e:
        _recusa(e)


@app.post("/api/processos/{pid}/liberar")
def liberar(pid: int, dados: dict | None = None, u=Depends(usuario)):
    return _acao(pipeline.liberar, pid, u, dados)


@app.post("/api/processos/{pid}/assumir")
def assumir(pid: int, dados: dict | None = None, u=Depends(usuario)):
    return _acao(pipeline.assumir, pid, u, dados)




@app.post("/api/processos/{pid}/cancelar")
def cancelar(pid: int, u=Depends(usuario)):
    return _acao(pipeline.cancelar, pid, u)


@app.post("/api/processos/{pid}/protocolar", status_code=202)
def protocolar(pid: int, dados: dict, u=Depends(usuario)):
    try:
        processo = db.um("SELECT sistema FROM processos WHERE id=?", (pid,))
        if processo and eh_eproc(processo["sistema"]):
            return eproc.iniciar(pid, json.dumps(dados), [], u)
        return protocolo.iniciar(pid, dados, u)
    except protocolo.ErroProtocolo as e:
        raise HTTPException(409, str(e)) from None


IdProcesso = Annotated[int, Field(strict=True, gt=0, le=2**63 - 1)]


@app.post("/api/fila/eproc/protocolos/previa")
def previa_eproc(ids: list[IdProcesso] = Body(embed=True, min_length=1), u=Depends(usuario)):
    return eproc.previa(ids, u)


class ConsultaEvento(BaseModel):
    versao: int
    assinatura: str
    evento: str


@app.post("/api/processos/{pid}/eproc/opcoes")
def consultar_evento_eproc(pid: int, pedido: ConsultaEvento, u=Depends(usuario)):
    try:
        return eproc.opcoes(pid, u, pedido)
    except eproc.Erro as exc:
        raise HTTPException(409, str(exc)) from None


# Renúncia ao prazo no eproc: o evento "Renúncia ao Prazo", sem documentos, encerra todos os prazos do processo.
@app.post("/api/processos/{pid}/eproc/renuncia/previa")
def previa_renuncia_eproc(pid: int, u=Depends(usuario)):
    return eproc_renuncia.previa(pid, u)


@app.post("/api/processos/{pid}/eproc/renunciar", status_code=202)
def renunciar_eproc(pid: int, pedido: eproc_renuncia.Pedido, u=Depends(usuario)):
    try:
        return eproc_renuncia.iniciar(pid, pedido, u)
    except eproc.Erro as exc:
        raise HTTPException(409, str(exc)) from None


@app.post("/api/processos/{pid}/eproc/protocolar", status_code=202)
async def protocolar_eproc(pid: int, request: Request, u=Depends(usuario)):
    async with request.form() as form:
        pedidos = form.getlist("pedido")
        anexos = form.getlist("anexos")
        if (len(pedidos) != 1 or not isinstance(pedidos[0], str)
                or any(not isinstance(a, UploadFile) for a in anexos) or set(form) - {"pedido", "anexos"}):
            raise HTTPException(400, "Confira o pedido de protocolo e os PDFs selecionados.")
        try:
            return await run_in_threadpool(eproc.iniciar, pid, pedidos[0], anexos, u)
        except eproc.Erro as exc:
            raise HTTPException(409, str(exc)) from None


class PedidoProtocolo(BaseModel):
    id: IdProcesso
    versao: int
    assinatura: str
    tipo: str
    catalogo_token: str = ""
    urgente: bool = False
    anexos: list[dict] = Field(default_factory=list, max_length=10)   # [{token, descricao}] (anexos_protocolo)


# Anexo do computador para o protocolo do Projudi: sobe ao ser escolhido; o pedido de protocolo leva o token.
@app.post("/api/processos/{pid}/protocolo/anexos")
async def anexo_protocolo(pid: int, request: Request, u=Depends(usuario)):
    async with request.form() as form:
        arquivo = form.get("arquivo")
        if not hasattr(arquivo, "read"):
            raise HTTPException(400, "Envie o arquivo PDF.")
        conteudo = await arquivo.read(anexos_protocolo.LIMITE_BYTES + 1)
        nome = arquivo.filename
    try:
        return await run_in_threadpool(anexos_protocolo.receber, pid, nome, conteudo, u)
    except anexos_protocolo.ErroAnexo as e:
        raise HTTPException(400, str(e)) from None


@app.post("/api/fila/projudi/protocolos/previa")
def previa_protocolos(ids: list[IdProcesso] = Body(embed=True, min_length=1), u=Depends(usuario)):
    return protocolo.previa_lote(ids, u)


@app.post("/api/fila/projudi/protocolos/catalogo")
def catalogo_protocolo(id: IdProcesso = Body(embed=True), u=Depends(usuario)):
    try:
        return protocolo.catalogo(id, u)
    except protocolo.ErroProtocolo as exc:
        raise HTTPException(409, str(exc)) from None

@app.post("/api/fila/projudi/protocolos", status_code=202)
def protocolar_lote(itens: list[PedidoProtocolo] = Body(min_length=1), digital: str = Body(), u=Depends(usuario)):
    if len({item.id for item in itens}) != len(itens):
        raise HTTPException(400, "Um processo aparece mais de uma vez no lote.")
    enfileirados, recusados = [], []
    for item in itens:
        try:
            if not item.catalogo_token and protocolo.exige_catalogo(item.id):
                raise protocolo.ErroProtocolo("Abra a confirmação atualizada e escolha o movimento do catálogo do Projudi.")
            protocolo.iniciar(item.id, {**item.model_dump(), "digital": digital}, u)
        except protocolo.ErroProtocolo as e:
            recusados.append({"id": item.id, "motivo": str(e)})
        else:
            enfileirados.append(item.id)
    return {"enfileirados": enfileirados, "recusados": recusados}


@app.post("/api/processos/{pid}/protocolos/{prot}/conferir")
def conferir_protocolo(pid: int, prot: int, dados: dict, u=Depends(usuario)):
    try:
        processo = db.um("SELECT sistema FROM processos WHERE id=?", (pid,))
        modulo = eproc if processo and eh_eproc(processo["sistema"]) else protocolo
        modulo.conferir(pid, prot, dados, u)
    except protocolo.ErroProtocolo as e:
        _recusa(e)
    return {"ok": True}


ChaveAto = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class AlvoRenuncia(BaseModel):
    id: IdProcesso
    chave: ChaveAto


class PedidoRenuncia(AlvoRenuncia):
    versao: int
    assinatura: str
    confirmar: Literal[True]
    confirmar_pendencia_cliente: StrictBool = False


# Renúncia de prazo no Projudi: uma intimação por pedido. Num processo com várias, cada prazo tem a própria confirmação.
@app.post("/api/fila/projudi/renuncias/previa")
def previa_renuncia(alvo: AlvoRenuncia, u=Depends(usuario)):
    return renuncia.previa(alvo.id, alvo.chave, u)


@app.post("/api/fila/projudi/renuncias", status_code=202)
def renunciar(pedido: PedidoRenuncia, u=Depends(usuario)):
    try:
        renuncia.iniciar(pedido.model_dump(), u)
    except renuncia.ErroRenuncia as e:
        _recusa(e)
    return {"ok": True}


@app.post("/api/processos/{pid}/renuncias/{rid}/conferir")
def conferir_renuncia(pid: int, rid: int, dados: dict, u=Depends(usuario)):
    try:
        renuncia.conferir(pid, rid, dados, u)
    except renuncia.ErroRenuncia as e:
        _recusa(e)
    return {"ok": True}


@app.post("/api/processos/{pid}/regra")
def regra_do_processo(pid: int, dados: dict, u=Depends(usuario)):
    """A regra sugerida na análise (editada ou não pelo usuário), redigida pela IA para as próximas peças."""
    r = pipeline.carregar(pid)
    numero = r["numero"] if r else pid
    try:
        return {"ok": True, **aprendizado.gerar(dados.get("texto") or "", u["id"], f"Gerada pela IA no processo {numero}",
                                                 contexto="Regra sugerida na análise de uma intimação, revisada pelo "
                                                          "usuário. Torne-a geral, para as próximas peças.")}
    except ValueError as e:
        _recusa(e)


# --------------------------------------------------------------------- chat de IA
def _chat(funcao, *args, **kwargs):
    try:
        return funcao(*args, **kwargs)
    except chat.Erro as e:
        raise HTTPException(e.status, str(e)) from None


@app.get("/api/chat/disponivel")
def chat_disponivel(u=Depends(usuario)):
    return chat.disponibilidade()


@app.get("/api/chat/conversas")
def chat_conversas(processo: int | None = None, todas: bool = False, u=Depends(usuario)):
    """Conversas do processo; sem processo, as do chat geral; com `todas`, todas as do usuário."""
    return {"conversas": chat.listar(u, processo, todas), **chat.disponibilidade()}


@app.post("/api/chat/conversas")
def chat_criar(processo_id: int | None = Body(None, embed=True), u=Depends(usuario)):
    return _chat(chat.criar, u, processo_id)


@app.patch("/api/chat/conversas/{cid}")
def chat_renomear(cid: int, titulo: str = Body(embed=True), u=Depends(usuario)):
    return _chat(chat.renomear, cid, u, titulo)


@app.post("/api/chat/conversas/{cid}/regras/{regra_id}/{acao}")
def chat_regra(cid: int, regra_id: str, acao: str, u=Depends(usuario)):
    """Salva no Aprendizado (ou descarta) a regra que a IA propôs na conversa."""
    return _chat(chat.regra, cid, regra_id, u, acao)


@app.get("/api/chat/mencoes")
def chat_mencoes(q: str = "", u=Depends(usuario)):
    return {"itens": busca.mencoes(q[:100])}


@app.get("/api/chat/resumo")
def chat_resumo(u=Depends(usuario)):
    return busca.resumo_do_dia()


@app.post("/api/chat/interno/{acao}")
def chat_interno(acao: str, request: Request, dados: dict = Body(default_factory=dict)):
    """Ferramentas do chat que precisam do servidor (consulta ao tribunal): só da própria máquina e com o token da
    resposta em andamento (chat.interno)."""
    if (request.client.host if request.client else "") not in ("127.0.0.1", "::1"):
        raise HTTPException(403, "Pedido recusado.")
    return _chat(chat.interno, request.headers.get("x-viajud-chat", ""), acao, dados)


@app.get("/api/chat/conversas/{cid}")
def chat_conversa(cid: int, u=Depends(usuario)):
    return _chat(chat.detalhe, cid, u)


@app.delete("/api/chat/conversas/{cid}")
def chat_apagar(cid: int, u=Depends(usuario)):
    _chat(chat.apagar, cid, u)
    return {"ok": True}


@app.post("/api/chat/conversas/{cid}/anexos")
async def chat_anexar(cid: int, request: Request, u=Depends(usuario)):
    async with request.form(max_files=1, max_fields=1, max_part_size=chat.LIMITE_ANEXO + 1024) as form:
        arquivo = form.get("arquivo")
        if not isinstance(arquivo, UploadFile) or set(form) - {"arquivo"}:
            raise HTTPException(400, "Envie um arquivo.")
        return await run_in_threadpool(_chat, chat.anexar, cid, u, arquivo.filename, arquivo.file)


@app.get("/api/chat/conversas/{cid}/anexos/{aid}")
def chat_anexo(cid: int, aid: int, u=Depends(usuario)):
    caminho, nome, tipo = _chat(chat.caminho_anexo, cid, aid, u)
    return FileResponse(caminho, media_type=tipo, filename=nome, content_disposition_type="inline")


@app.delete("/api/chat/conversas/{cid}/anexos/{aid}")
def chat_remover_anexo(cid: int, aid: int, u=Depends(usuario)):
    _chat(chat.remover_anexo, cid, aid, u)
    return {"ok": True}


@app.post("/api/chat/conversas/{cid}/mensagens", status_code=202)
def chat_enviar(cid: int, request: Request, texto: str = Body("", embed=True), anexos: list[int] = Body([], embed=True),
                mencoes: list[dict] = Body([], embed=True), u=Depends(usuario)):
    servidor = request.scope.get("server") or ("127.0.0.1", 8765)
    base = f"http://{'127.0.0.1' if servidor[0] in ('0.0.0.0', '::', None) else servidor[0]}:{servidor[1]}"
    return _chat(chat.enviar, cid, u, texto, anexos, mencoes, base)


@app.get("/api/chat/conversas/{cid}/eventos")
def chat_eventos(cid: int, request: Request, desde: int = 0, u=Depends(usuario)):
    _chat(chat.detalhe, cid, u)                        # confere o dono antes de abrir o fluxo
    ultimo = request.headers.get("last-event-id", "")
    inicio = int(ultimo) if ultimo.isdigit() else max(0, desde)
    return StreamingResponse(chat.fluxo(cid, u, inicio, request.is_disconnected), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.post("/api/chat/conversas/{cid}/parar")
def chat_parar(cid: int, u=Depends(usuario)):
    return {"ok": True, "parado": _chat(chat.parar, cid, u)}


@app.post("/api/chat/conversas/{cid}/propostas/{prop}/gerar")
def chat_gerar(cid: int, prop: str, orientacao: str = Body(embed=True), salvar_regra: bool = Body(False, embed=True),
               anexos: list[int] = Body([], embed=True), u=Depends(usuario)):
    return _chat(chat.gerar, cid, prop, u, orientacao, salvar_regra, anexos)


@app.post("/api/chat/conversas/{cid}/propostas/{prop}/descartar")
def chat_descartar(cid: int, prop: str, u=Depends(usuario)):
    return _chat(chat.descartar, cid, prop, u)


def _arquivo_seguro(caminho):
    alvo = (SAIDA / caminho).resolve()
    if SAIDA.resolve() not in alvo.parents or not alvo.is_file():
        raise HTTPException(404, "Arquivo não encontrado.")
    return alvo


@app.get("/api/arquivos/{caminho:path}")
def arquivo(caminho: str, ver: int = 0, u=Depends(usuario)):
    alvo = _arquivo_seguro(caminho)
    historico = analise.pacote_historico_local(alvo)
    if historico is not None:
        disposicao = "inline" if ver else f"attachment; filename*=UTF-8''{quote(alvo.name)}"
        return Response(historico, media_type="text/plain; charset=utf-8", headers={"Content-Disposition": disposicao})
    if ver and alvo.suffix.lower() in (".pdf", ".md"):
        tipo = "application/pdf" if alvo.suffix.lower() == ".pdf" else "text/plain; charset=utf-8"
        return FileResponse(alvo, media_type=tipo, headers={"Content-Disposition": "inline"})
    return FileResponse(alvo, filename=alvo.name)


JA_COMPRIMIDOS = (".pdf", ".zip", ".docx", ".xlsx", ".png", ".jpg", ".jpeg")


@app.post("/api/zip")
def baixar_zip(dados: dict, u=Depends(usuario)):
    ids = [int(i) for i in dados.get("ids") or []]
    # Em arquivo temporário (não na memória): o processo completo exportado pode ter dezenas de MB por processo.
    temporario = tempfile.NamedTemporaryFile(prefix="fl-zip-", suffix=".zip", delete=False)
    temporario.close()
    caminho_zip = Path(temporario.name)
    n = 0
    with zipfile.ZipFile(caminho_zip, "w", zipfile.ZIP_DEFLATED) as z:
        for pid in ids:
            r = pipeline.carregar(pid)
            for a in db.json_carregar(r.get("arquivos") if r else None, []) or []:
                if dados.get("somente_pdf") and not a["nome"].lower().endswith(".pdf"):
                    continue
                try:
                    alvo = _arquivo_seguro(a["caminho"])
                    historico = analise.pacote_historico_local(alvo)
                    if historico is None:
                        z.write(alvo, arcname=a["nome"], compress_type=zipfile.ZIP_STORED
                                if alvo.suffix.lower() in JA_COMPRIMIDOS else zipfile.ZIP_DEFLATED)
                    else:
                        z.writestr(zipfile.ZipInfo.from_file(alvo, a["nome"]), historico, compress_type=z.compression)
                    n += 1
                except HTTPException:
                    continue
    if not n:
        caminho_zip.unlink(missing_ok=True)
        raise HTTPException(400, "Nenhum arquivo gerado nos processos selecionados.")
    nome = f"Peças Viajud {horario.hoje():%d-%m-%Y}.zip"
    return FileResponse(caminho_zip, media_type="application/zip", background=BackgroundTask(caminho_zip.unlink, missing_ok=True),
                        headers={"Content-Disposition": f"attachment; filename=\"pecas.zip\"; filename*=UTF-8''{quote(nome)}"})


# --------------------------------------------------------------------- cálculo
@app.get("/api/calculo/opcoes")
def calculo_opcoes(u=Depends(usuario)):
    o = calculo.opcoes()
    o["indice_padrao"] = db.cfg_ler("indice_padrao", "ipca15")
    o["metodo_padrao"] = db.cfg_ler("metodo_correcao", "pro_rata")
    o["status_indices"] = indices.status()
    return o


@app.post("/api/calculo")
def calcular(dados: dict, u=Depends(usuario)):
    try:
        return calculo.para_json(calculo.calcular(dados))
    except calculo.ErroCalculo as e:
        _recusa(e)


@app.post("/api/calculo/documento")
def calculo_documento(dados: dict, u=Depends(usuario)):
    try:
        r = calculo.calcular(dados)
    except calculo.ErroCalculo as e:
        _recusa(e)
    pasta = TRABALHO / "calculos_avulsos"
    pasta.mkdir(parents=True, exist_ok=True)
    nome = "Demonstrativo de cálculo" + (f" {dados.get('autos')}" if dados.get("autos") else "")
    try:
        arquivos = gerador.gerar_demonstrativo(r, nome, pasta)
    except RuntimeError as e:
        _recusa(e)
    return {"ok": True, "arquivos": arquivos, "resultado": calculo.para_json(r)}


@app.get("/api/indices")
def ver_indices(serie: str = "ipca15", u=Depends(usuario)):
    return {"status": indices.status(), "tabela": indices.tabela(serie, 36)}


@app.post("/api/indices/atualizar")
def atualizar_indices(u=Depends(usuario)):
    threading.Thread(target=indices.atualizar, daemon=True, name="indices-manual").start()
    return {"ok": True}


# ----------------------------------------------------------------- aprendizado
@app.get("/api/regras")
def regras(u=Depends(usuario)):
    return {"regras": aprendizado.listar(), "escopos": aprendizado.escopos_em_uso()}


@app.post("/api/regras")
def criar_regra(dados: dict, u=Depends(usuario)):
    """Gera a regra pela IA a partir do pedido do usuário: só o texto redigido por ela (e o escopo que ela escolher)
    vai para as regras. Chamada demorada (uma consulta à IA)."""
    try:
        return {"ok": True, **aprendizado.gerar(dados.get("texto"), u["id"], "Gerada pela IA na tela Aprendizado")}
    except ValueError as e:
        _recusa(e)


@app.patch("/api/regras/{rid}")
def alterar_regra(rid: int, dados: dict, u=Depends(usuario)):
    try:
        aprendizado.alterar(rid, dados.get("texto"), None, dados.get("ativo"))   # o escopo é escolhido pela IA
    except ValueError as e:
        _recusa(e)
    return {"ok": True}


@app.delete("/api/regras/{rid}")
def excluir_regra(rid: int, u=Depends(usuario)):
    aprendizado.excluir(rid)
    return {"ok": True}


@app.get("/api/regras/exportar")
def exportar_regras(u=Depends(usuario)):
    return PlainTextResponse(aprendizado.exportar_markdown(),
                             headers={"Content-Disposition": "attachment; filename=regras-viajud.md"})


# --------------------------------------------------------------- configurações
@app.get("/api/config")
def ver_config(u=Depends(usuario)):
    cfg = {k: db.cfg_ler(k, PADROES.get(k, "")) for k in CONFIG_EDITAVEL}
    return {"config": cfg, "segredos": {k: cripto.segredo_definido(k) for k in SEGREDOS},
            "sistemas": {s: sistemas.estado(s) for s in SISTEMAS}, "claude": analise.versao_claude(),
            "codex": codex.disponibilidade(),
            "soffice": bool(gerador.soffice()), "versao": VERSAO, "admin": u["admin"], "certificado": certificado.info()}


@app.put("/api/config/certificado")
async def salvar_certificado(request: Request, u=Depends(admin)):
    # Limita inclusive transferências em blocos e mantém o arquivo em memória.
    corpo = bytearray()
    async for parte in request.stream():
        if len(corpo) + len(parte) > certificado.LIMITE_PFX * 4 // 3 + 16384:
            raise HTTPException(413, "O .pfx deve ter até 1 MB.")
        corpo.extend(parte)
    try:
        dados = json.loads(corpo)
    except (ValueError, UnicodeError):
        raise HTTPException(400, "Não foi possível ler o certificado enviado.") from None
    try:
        await run_in_threadpool(certificado.salvar, dados)
    except certificado.ErroCertificado as e:
        _recusa(e)
    return {"ok": True}


@app.delete("/api/config/certificado")
def remover_certificado(u=Depends(admin)):
    db.executar("DELETE FROM certificado_projudi WHERE id=1")
    return {"ok": True}


@app.post("/api/config")
def gravar_config(dados: dict, u=Depends(admin)):
    valores = {k: str(v if v is not None else "").strip() for k, v in dados.items() if k in CONFIG_EDITAVEL}
    for s in SISTEMAS_EPROC:
        chave = f"{s}_url_login"
        if chave in valores:
            _validar_url_eproc(valores[chave], s)
            if db.cfg_ler(chave, "") != valores[chave]:
                valores[f"{s}_renovar_sessao"] = secrets.token_hex(16)
    try:
        for k in ("codex_modelo", "openai_modelo", "claude_modelo"):
            if k in valores:
                valores[k] = openai_ia.validar_modelo(valores[k], opcional=k != "openai_modelo")
        for k in ("claude_esforco", "codex_esforco", "openai_esforco"):
            if k in valores:
                valores[k] = modelos_ia.validar_esforco(valores[k])
        if valores.get("claude_esforco"):
            aceitos = modelos_ia.esforcos_claude(valores.get("claude_modelo", db.cfg_ler("claude_modelo", "opus")))
            if aceitos is not None and valores["claude_esforco"] not in aceitos:
                raise ValueError("O modelo escolhido não aceita esse nível de inteligência.")
        if "provedor_ia" in valores:
            p = valores["provedor_ia"]
            if p not in openai_ia.PROVEDORES:
                raise ValueError("Escolha um dos provedores de IA disponíveis.")
            if p == "codex" and not all(codex.disponibilidade().values()):
                raise ValueError("Conecte o Codex CLI antes de usá-lo nas análises.")
            if p == "openai" and not cripto.segredo_definido("openai_api_key"):
                raise ValueError("Salve uma chave da OpenAI antes de usá-la nas análises.")
        if "claude_timeout_min" in valores:
            limite = valores["claude_timeout_min"]
            if not limite.isascii() or not limite.isdigit() or len(limite) > 2 or not 5 <= int(limite) <= 90:
                raise ValueError("Escolha um tempo limite entre 5 e 90 minutos.")
        if "coleta_modo" in valores and valores["coleta_modo"] not in ("exportacao", "documentos"):
            raise ValueError("Escolha a exportação completa ou a leitura documento a documento.")
        if "max_chars_pacote" in valores:
            limite = valores["max_chars_pacote"]
            if not limite.isascii() or not limite.isdigit() or not 20000 <= int(limite) <= 400000:
                raise ValueError("O texto na íntegra por pacote deve ficar entre 20.000 e 400.000 caracteres.")
        for chave in ("ocr_ativo", "projudi_sociedade", "pesquisa_web"):
            if chave in valores and valores[chave] not in ("0", "1"):
                raise ValueError("Valor inválido nas opções.")
        faixas = {"max_docs": (5, 40, "Documentos enviados por inteiro"), "analises_simultaneas": (1, 6, "Análises ao mesmo tempo"),
                  "tentativas_gerador": (0, 4, "Novas tentativas"), "max_chars_documento": (10, 400000, "Limite por documento")}
        for chave, (minimo, maximo, nome) in faixas.items():
            if chave in valores:
                v = valores[chave]
                if not v.isascii() or not v.isdigit() or not minimo <= int(v) <= maximo:
                    raise ValueError(f"{nome}: use um número inteiro entre {minimo} e {maximo}.")
        if "ocr_max_paginas" in valores:
            limite = valores["ocr_max_paginas"]
            if not limite.isascii() or not limite.isdigit() or not 0 <= int(limite) <= 2000:
                raise ValueError("O limite de páginas de OCR deve ficar entre 0 e 2.000.")
        if "lista_auto_min" in valores:
            v = valores["lista_auto_min"]
            if not v.isascii() or not v.isdigit() or not (int(v) == 0 or 10 <= int(v) <= 240):
                raise ValueError("Atualização automática: use de 10 a 240 minutos, ou 0 para desligar.")
            valores["lista_auto_min"] = str(int(v))
        for chave in ("lista_auto_inicio", "lista_auto_fim"):
            if chave in valores:
                try:
                    valores[chave] = agenda.validar_horario(valores[chave])
                except (ValueError, TypeError):
                    raise ValueError("Horário da atualização automática: use o formato HH:MM.") from None
    except ValueError as e:
        _recusa(e)
    db.cfg_gravar_varios({k: v[:500] for k, v in valores.items()})
    return {"ok": True}


def _chave_openai(valor):
    if not isinstance(valor, str):
        raise HTTPException(400, "Informe uma chave de API válida.")
    valor = valor.strip()
    if len(valor) > 4096 or any(not 33 <= ord(c) <= 126 for c in valor):
        raise HTTPException(400, "A chave da API deve ser colada inteira, sem espaços internos.")
    return valor


@app.put("/api/ia/openai")
def salvar_openai(dados: dict, u=Depends(admin)):
    try:
        modelo = openai_ia.validar_modelo(dados.get("modelo"))
        esforco = modelos_ia.validar_esforco(dados.get("esforco"))
    except ValueError as e:
        _recusa(e)
    valores = {"openai_modelo": modelo, "openai_esforco": esforco}
    chave = _chave_openai(dados.get("chave", ""))
    if chave:
        valores["openai_api_key"] = cripto.cifrar(chave)
    elif not cripto.segredo_definido("openai_api_key"):
        raise HTTPException(400, "Informe a chave para conectar a OpenAI API.")
    db.cfg_gravar_varios(valores)
    return {"ok": True, "modelo": modelo}


@app.get("/api/ia/modelos/{provedor}")
async def modelos_ia_disponiveis(provedor: Literal["claude", "codex", "openai"], atualizar: bool = False,
                                 u=Depends(admin)):
    if atualizar:
        modelos_ia.limpar_cache()
    return await modelos_ia.listar(provedor)


@app.get("/api/ia/uso")
def uso_ia(dias: int = 30, u=Depends(admin)):
    """Chamadas e custo do Claude por tarefa e nível, para conferir a economia da escolha automática."""
    return roteador.resumo_uso(max(1, min(dias, 365)))


@app.get("/api/ia/codex")
def estado_codex(u=Depends(admin)):
    return codex.estado(u["id"])


@app.post("/api/ia/codex/conectar")
def conectar_codex(u=Depends(admin)):
    try:
        return codex.iniciar(u["id"])
    except ValueError as e:
        _recusa(e)


@app.post("/api/ia/codex/cancelar")
def cancelar_codex(dados: dict, u=Depends(admin)):
    try:
        return codex.cancelar(u["id"], dados.get("tentativa"))
    except ValueError as e:
        raise HTTPException(409, str(e))


@app.post("/api/ia/codex/desconectar")
def desconectar_codex(u=Depends(admin)):
    try:
        return codex.desconectar(u["id"])
    except ValueError as e:
        raise HTTPException(409, str(e))


@app.post("/api/ia/{provedor}/testar")
async def testar_ia(provedor: Literal["codex", "openai"], u=Depends(admin)):
    return await openai_ia.testar(provedor)


@app.post("/api/config/segredos")
def gravar_segredos(dados: dict, u=Depends(admin)):
    valores = {}
    alterados = set()
    for k, v in (dados or {}).items():
        if k not in SEGREDOS or v is None:
            continue
        v = _chave_openai(v) if k == "openai_api_key" else str(v)
        if not k.endswith("_senha"):
            v = v.strip()
        if k.endswith("_totp") and v:
            try:
                v = sistemas.segredo_totp(v)
            except (ValueError, TypeError):
                raise HTTPException(400, "Chave TOTP inválida. Cole a chave em base32 ou o endereço otpauth:// do QR code.") from None
        if v:
            valores[k] = v
    urls = {s + "_url_login": str(dados[s + "_url_login"] or "").strip()
            for s in SISTEMAS if s + "_url_login" in dados}
    for s in SISTEMAS_EPROC:
        if f"{s}_url_login" in urls:
            _validar_url_eproc(urls[f"{s}_url_login"], s)
    with db.conexao() as con:
        con.execute("BEGIN IMMEDIATE")
        for k, v in {**valores, **urls}.items():
            atual = con.execute("SELECT valor FROM config WHERE chave=?", (k,)).fetchone()
            anterior = atual[0] if atual else ""
            if (cripto.decifrar(anterior) if k in SEGREDOS else anterior) != v:
                con.execute("INSERT OR REPLACE INTO config(chave,valor) VALUES(?,?)",
                            (k, cripto.cifrar(v) if k in SEGREDOS else v))
                alterados.add(_sistema_da_chave(k))
        for k in dados.get("limpar") or []:
            if k in SEGREDOS and con.execute("DELETE FROM config WHERE chave=?", (k,)).rowcount:
                alterados.add(_sistema_da_chave(k))
        for s in SISTEMAS_EPROC:
            if s in alterados:
                con.execute("INSERT OR REPLACE INTO config VALUES(?, ?)", (f"{s}_renovar_sessao", secrets.token_hex(16)))
    for s in SISTEMAS:
        if s in alterados:
            sistemas.credenciais_alteradas(s)
    return {"ok": True}


def _validar_url_eproc(url, sistema="eproc"):
    if url and (not sistemas.host_eproc(url, sistema) or len(url) > 500):
        raise HTTPException(400, f"Use o endereço HTTPS do eproc de primeiro grau ou do login oficial do {TRIBUNAL[sistema]}.")


@app.post("/api/claude/testar")
def testar_claude(u=Depends(usuario)):
    return analise.testar_claude()


def _nav(sistema):
    if sistema not in SISTEMAS:
        raise HTTPException(400, "Sistema desconhecido.")
    return sistemas.navegador(sistema)


def _executar(sistema, comando, *args, timeout=240):
    try:
        return _nav(sistema).executar(comando, *args, timeout=timeout)
    except sistemas.ErroSistema as e:
        raise HTTPException(400, str(e))
    except TimeoutError:
        raise HTTPException(504, "O navegador do servidor está ocupado. Tente de novo em instantes.")


@app.post("/api/sistemas/{sistema}/testar")
def testar_sistema(sistema: str, u=Depends(usuario)):
    return _executar(sistema, "testar", timeout=480)      # até três tentativas de login, se o tribunal oscilar


@app.get("/api/sistemas/{sistema}/tela")
def tela(sistema: str, u=Depends(usuario)):
    r = _executar(sistema, "tela", timeout=90)
    return Response(r["imagem"], media_type="image/jpeg", headers={"X-Url": r["url"][:300]})


@app.post("/api/sistemas/{sistema}/clicar")
def clicar(sistema: str, dados: dict, u=Depends(usuario)):
    return _executar(sistema, "clicar", dados.get("x", 0), dados.get("y", 0))


@app.post("/api/sistemas/{sistema}/digitar")
def digitar(sistema: str, dados: dict, u=Depends(usuario)):
    return _executar(sistema, "digitar", dados.get("texto") or "")


@app.post("/api/sistemas/{sistema}/tecla")
def tecla(sistema: str, dados: dict, u=Depends(usuario)):
    return _executar(sistema, "tecla", dados.get("tecla") or "")


@app.post("/api/sistemas/{sistema}/rolar")
def rolar(sistema: str, dados: dict, u=Depends(usuario)):
    return _executar(sistema, "rolar", dados.get("dy", 400))


@app.post("/api/sistemas/{sistema}/inicio")
def ir_inicio(sistema: str, u=Depends(usuario)):
    return _executar(sistema, "ir_login")


@app.post("/api/sistemas/{sistema}/fechar")
def fechar_navegador(sistema: str, u=Depends(usuario)):
    return _executar(sistema, "sair")


@app.get("/api/sistemas/{sistema}/codigo")
def codigo_totp(sistema: str, u=Depends(admin)):
    return _executar(sistema, "codigo_atual", timeout=30)


@app.get("/api/diagnostico/{nome}")
def diagnostico(nome: str, u=Depends(usuario)):
    alvo = (DIAGNOSTICO / Path(nome).name)
    if not alvo.is_file():
        raise HTTPException(404, "Imagem não encontrada.")
    return FileResponse(alvo, media_type="image/png")


# ----------------------------------------------------------------- interface
app.mount("/static", StaticFiles(directory=str(WEB)), name="static")


@app.get("/")
def raiz():
    return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})
