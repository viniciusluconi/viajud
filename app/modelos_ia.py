"""Modelos e níveis de inteligência (esforço de raciocínio) que cada provedor de IA oferece.

- Claude Code: lista oficial de modelos atuais (aliases e identificadores completos) e o --effort do CLI.
- Codex CLI: catálogo da própria conta (`codex debug models`), com os níveis aceitos por modelo.
- OpenAI API: modelos liberados para a chave (GET /v1/models); os níveis vêm do catálogo do Codex quando o
  modelo aparece nele.
Em todos, o administrador pode digitar outro identificador de modelo.
"""
import hashlib
import json
import subprocess
import threading
import time

import httpx
from starlette.concurrency import run_in_threadpool

from . import codex, cripto

ESFORCOS = ("none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra")
NOMES_ESFORCO = {"none": "Nenhum", "minimal": "Mínimo", "low": "Baixo", "medium": "Médio", "high": "Alto",
                 "xhigh": "Muito alto", "max": "Máximo", "ultra": "Ultra (com delegação de tarefas)"}

CLAUDE_CINCO = ["low", "medium", "high", "xhigh", "max"]
CLAUDE_46 = ["low", "medium", "high", "max"]          # xhigh chegou com o Opus 4.7
# (identificador, nome, níveis aceitos, nível padrão do modelo)
CLAUDE = [
    ("fable", "Fable · versão mais recente", CLAUDE_CINCO, "high"),
    ("opus", "Opus · versão mais recente", CLAUDE_CINCO, ""),
    ("sonnet", "Sonnet · versão mais recente", CLAUDE_CINCO, ""),
    ("haiku", "Haiku · versão mais recente", CLAUDE_CINCO, ""),
    ("claude-fable-5-2", "Claude Fable 5.2", CLAUDE_CINCO, "high"),
    ("claude-fable-5-1", "Claude Fable 5.1", CLAUDE_CINCO, "high"),
    ("claude-fable-5", "Claude Fable 5", CLAUDE_CINCO, "high"),
    ("claude-opus-5-5", "Claude Opus 5.5", CLAUDE_CINCO, "medium"),
    ("claude-opus-5", "Claude Opus 5", CLAUDE_CINCO, "high"),
    ("claude-opus-4-8", "Claude Opus 4.8", CLAUDE_CINCO, "high"),
    ("claude-opus-4-7", "Claude Opus 4.7", CLAUDE_CINCO, "high"),
    ("claude-opus-4-6", "Claude Opus 4.6", CLAUDE_46, "high"),
    ("claude-sonnet-5-5", "Claude Sonnet 5.5", CLAUDE_CINCO, "high"),
    ("claude-sonnet-5", "Claude Sonnet 5", CLAUDE_CINCO, "high"),
    ("claude-sonnet-4-6", "Claude Sonnet 4.6", CLAUDE_46, "high"),
    ("claude-haiku-5-5", "Claude Haiku 5.5", CLAUDE_CINCO, "medium"),
    ("claude-haiku-4-5", "Claude Haiku 4.5", [], ""),   # sem ajuste de esforço
]
GENERICOS = ["low", "medium", "high"]
EXCLUIR_OPENAI = ("audio", "realtime", "tts", "transcribe", "image", "embedding", "moderation", "search",
                  "dall-e", "whisper", "instruct", "babbage", "davinci")
MODELOS_OPENAI = "https://api.openai.com/v1/models"
VALIDADE = 600

_cache = {}
_trava = threading.Lock()


class ErroCatalogo(RuntimeError):
    pass


def _item(ident, nome, esforcos, padrao=""):
    return {"id": ident, "nome": nome, "esforcos": list(esforcos), "esforco_padrao": padrao or ""}


def validar_esforco(valor):
    valor = str(valor or "").strip().lower()
    if valor and valor not in ESFORCOS:
        raise ValueError("Escolha um dos níveis de inteligência disponíveis.")
    return valor


def esforcos_claude(modelo):
    """Níveis aceitos por um modelo da lista; None para um identificador digitado (não há como conferir)."""
    for ident, _, esforcos, _ in CLAUDE:
        if ident == modelo:
            return esforcos
    return None


def _guardado(chave, gerar):
    with _trava:
        item = _cache.get(chave)
        if item and time.monotonic() - item[0] < VALIDADE:
            return item[1]
    valor = gerar()
    with _trava:
        _cache[chave] = (time.monotonic(), valor)
    return valor


def limpar_cache():
    with _trava:
        _cache.clear()


def _catalogo_codex():
    disp = codex.disponibilidade()
    if not disp["instalado"]:
        raise ErroCatalogo("O Codex CLI não está instalado no servidor.")
    args = [*codex.comando(), "debug", "models"]

    def rodar():
        return subprocess.run(args, capture_output=True, text=True, timeout=45, cwd=str(codex.PERFIL.parent),
                              env=codex.ambiente(codex.PERFIL))
    try:
        if disp["conectado"]:
            with codex.usar_sessao():
                proc = rodar()
        else:
            proc = rodar()
        dados = json.loads(proc.stdout or "{}")
    except (subprocess.TimeoutExpired, ValueError, OSError):
        raise ErroCatalogo("Não foi possível ler a lista de modelos do Codex. Tente novamente.") from None
    modelos = []
    for m in sorted(dados.get("models") or [], key=lambda m: m.get("priority") or 999):
        slug = str(m.get("slug") or "")
        if not slug or m.get("visibility") == "hide":
            continue
        niveis = [n.get("effort") for n in m.get("supported_reasoning_levels") or [] if isinstance(n, dict)]
        modelos.append({**_item(slug, m.get("display_name") or slug, [n for n in niveis if n in ESFORCOS],
                                m.get("default_reasoning_level") or ""),
                        "descricao": m.get("description") or "", "api": bool(m.get("supported_in_api"))})
    if not modelos:
        raise ErroCatalogo("O Codex não devolveu modelos. Confira a conexão da conta.")
    return modelos


def catalogo_codex():
    return _guardado("codex", _catalogo_codex)


async def _modelos_openai(chave):
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(30, connect=15), follow_redirects=False) as cliente:
            r = await cliente.get(MODELOS_OPENAI, headers={"Authorization": "Bearer " + chave})
    except httpx.RequestError:
        raise ErroCatalogo("Não foi possível acessar a OpenAI API. Verifique a conexão do servidor.") from None
    if r.status_code == 401:
        raise ErroCatalogo("A chave da OpenAI foi recusada. Substitua a chave em Configurações.")
    if not r.is_success:
        raise ErroCatalogo(f"A OpenAI API não devolveu a lista de modelos (HTTP {r.status_code}).")
    ids = [str(m.get("id") or "") for m in r.json().get("data") or []]
    return [i for i in ids if i and not any(x in i.lower() for x in EXCLUIR_OPENAI)]


async def listar(provedor):
    """{"modelos": [...], "fonte": texto, "aviso": texto} para a tela de Configurações."""
    if provedor == "claude":
        return {"modelos": [_item(*m) for m in CLAUDE], "fonte": "Modelos atuais do Claude", "aviso": ""}
    if provedor == "codex":
        try:
            modelos = await run_in_threadpool(catalogo_codex)
            return {"modelos": modelos, "fonte": "Catálogo da conta do ChatGPT", "aviso": ""}
        except ErroCatalogo as e:
            return {"modelos": [], "fonte": "", "aviso": str(e)}
    chave = cripto.segredo_ler("openai_api_key")
    if not chave:
        return {"modelos": [], "fonte": "", "aviso": "Salve a chave da OpenAI para carregar os modelos disponíveis."}
    try:
        marca = hashlib.sha256(chave.encode()).hexdigest()[:16]      # outra chave, outra lista
        ids = await _guardado_async("openai:" + marca, lambda: _modelos_openai(chave))
    except ErroCatalogo as e:
        return {"modelos": [], "fonte": "", "aviso": str(e)}
    try:
        conhecidos = {m["id"]: m for m in await run_in_threadpool(catalogo_codex)}
    except ErroCatalogo:
        conhecidos = {}
    modelos = []
    for i in ids:
        m = conhecidos.get(i)
        # "ultra" delega tarefas dentro do Codex; na API vale só o raciocínio
        niveis = [n for n in m["esforcos"] if n != "ultra"] if m else GENERICOS
        modelos.append(_item(i, m["nome"] if m else i, niveis, m["esforco_padrao"] if m else ""))
    modelos.sort(key=lambda m: m["id"], reverse=True)               # versões mais novas primeiro
    modelos.sort(key=lambda m: m["id"] not in conhecidos)           # e os do catálogo do Codex no topo
    return {"modelos": modelos, "fonte": "Modelos liberados para a chave", "aviso": ""}


async def _guardado_async(chave, gerar):
    with _trava:
        item = _cache.get(chave)
        if item and time.monotonic() - item[0] < VALIDADE:
            return item[1]
    valor = await gerar()
    with _trava:
        _cache[chave] = (time.monotonic(), valor)
    return valor
