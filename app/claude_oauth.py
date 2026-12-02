"""Conexão da assinatura do Claude pelo app web (OAuth com PKCE, o mesmo fluxo do `claude setup-token`).

O administrador abre a página de autorização da Anthropic, entra na conta e cola de volta o código exibido.
O servidor troca o código por um token de longa duração e o guarda criptografado; o Claude Code o recebe
em CLAUDE_CODE_OAUTH_TOKEN (analise.ambiente). Usa o identificador de cliente público do Claude Code.
"""
import base64
import hashlib
import re
import secrets
import threading
import time

import httpx

from . import cripto, db

CLIENT_ID = "9d1c250a-e61b-44d9-88ed-5944d1962f5e"
AUTORIZAR = "https://claude.ai/oauth/authorize"
TOKEN = ("https://platform.claude.com/v1/oauth/token", "https://console.anthropic.com/v1/oauth/token")
REDIRECIONAMENTO = "https://platform.claude.com/oauth/code/callback"
ESCOPO = "user:inference"
VALIDADE = 365 * 24 * 3600          # como o setup-token: um ano
DURACAO_PEDIDO = 15 * 60

_trava = threading.Lock()
_pedidos = {}                      # usuario -> {id, verificador, estado, expira}


def _b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def iniciar(usuario):
    verificador = _b64(secrets.token_bytes(32))
    pedido = {"id": secrets.token_hex(8), "verificador": verificador, "estado": _b64(secrets.token_bytes(32)),
              "expira": time.time() + DURACAO_PEDIDO}
    with _trava:
        _pedidos[usuario] = pedido
    consulta = httpx.QueryParams({
        "code": "true", "client_id": CLIENT_ID, "response_type": "code", "redirect_uri": REDIRECIONAMENTO,
        "scope": ESCOPO, "code_challenge": _b64(hashlib.sha256(verificador.encode()).digest()),
        "code_challenge_method": "S256", "state": pedido["estado"]})
    return {"tentativa": pedido["id"], "url": f"{AUTORIZAR}?{consulta}"}


def concluir(usuario, tentativa, codigo):
    codigo = (codigo or "").strip()
    with _trava:
        p = _pedidos.get(usuario)
        if not p or p["id"] != tentativa or p["expira"] < time.time():
            _pedidos.pop(usuario, None)
            raise ValueError("A autorização expirou. Clique em Conectar para começar de novo.")
    codigo, _, estado = codigo.partition("#")
    if not re.fullmatch(r"[\w\-.~]{10,2048}", codigo) or (estado and estado != p["estado"]):
        raise ValueError("Código inválido. Cole o código completo exibido pela Anthropic.")
    corpo = {"grant_type": "authorization_code", "code": codigo, "redirect_uri": REDIRECIONAMENTO,
             "client_id": CLIENT_ID, "code_verifier": p["verificador"], "state": p["estado"],
             "expires_in": VALIDADE}
    resposta = None
    for url in TOKEN:
        try:
            resposta = httpx.post(url, json=corpo, timeout=30)
        except httpx.HTTPError:
            continue
        if resposta.status_code != 404:
            break
    if resposta is None:
        raise ValueError("Não foi possível falar com a Anthropic. Tente novamente.")
    try:
        token = resposta.json().get("access_token") if resposta.status_code == 200 else None
    except ValueError:
        token = None
    if not token:
        raise ValueError("A Anthropic recusou o código. Gere um novo clicando em Conectar.")
    with _trava:
        _pedidos.pop(usuario, None)
    cripto.segredo_gravar("claude_token", token)
    db.cfg_gravar("claude_modo", "assinatura")


def desconectar():
    with db.conexao() as con:
        con.execute("DELETE FROM config WHERE chave='claude_token'")
