"""Conexão da assinatura do Claude por OAuth (PKCE), com a Anthropic simulada."""
import hashlib
import base64
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import httpx

from fastapi.testclient import TestClient

from test_protocolo_projudi import main
from app import analise, claude_oauth, cripto


def teste():
    r = claude_oauth.iniciar(1)
    q = parse_qs(urlparse(r["url"]).query)
    assert q["client_id"] == [claude_oauth.CLIENT_ID] and q["code_challenge_method"] == ["S256"]
    estado = q["state"][0]
    ver = claude_oauth._pedidos[1]["verificador"]
    assert q["code_challenge"][0] == base64.urlsafe_b64encode(hashlib.sha256(ver.encode()).digest()).rstrip(b"=").decode()

    vistos = []

    def falso(url, json, timeout):
        vistos.append(json)
        return httpx.Response(200, json={"access_token": "tok-fictício", "expires_in": json["expires_in"]})

    for ruim in ("curto", "codigo-valido-123456#estado-errado"):
        try:
            claude_oauth.concluir(1, r["tentativa"], ruim)
            raise AssertionError("aceitou código inválido")
        except ValueError:
            pass
    with patch.object(httpx, "post", falso):
        claude_oauth.concluir(1, r["tentativa"], f"codigo-valido-123456#{estado}")
    assert vistos[0]["code_verifier"] == ver and vistos[0]["grant_type"] == "authorization_code"
    assert cripto.segredo_ler("claude_token") == "tok-fictício"
    assert analise.ambiente()["CLAUDE_CODE_OAUTH_TOKEN"] == "tok-fictício"
    try:
        claude_oauth.concluir(1, r["tentativa"], "codigo-valido-123456")
        raise AssertionError("reutilizou o pedido")
    except ValueError:
        pass
    claude_oauth.desconectar()
    assert not cripto.segredo_definido("claude_token")
    print("ok")


if __name__ == "__main__":
    with TestClient(main.app):       # a subida do app cria o banco temporário
        teste()
