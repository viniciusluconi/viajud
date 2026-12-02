"""Login real do aplicativo com as páginas do TJPR simuladas inteiramente no Chromium."""
import base64
import os
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
SSO = "https://sso.tjpr.jus.br"
PORTAL = "https://eproc1g.tjpr.jus.br"
PAINEL = PORTAL + "/eproc/controlador.php?acao=painel_adv_listar"
CHAVE = "JBSWY3DPEHPK3PXP"
SENHA = "  senha de teste  "
H = {"X-VIAJUD": "1"}


def vetores(sistemas):
    for algoritmo, chave, esperado in [
        ("SHA1", b"1234567890" * 2, "94287082"), ("SHA256", b"1234567890" * 3 + b"12", "46119246"),
        ("SHA512", b"1234567890" * 6 + b"1234", "90693936"),
    ]:
        b32 = base64.b32encode(chave).decode().rstrip("=")
        uri = f"otpauth://totp/escritorio?secret={b32}&algorithm={algoritmo}&digits=8&period=60"
        salvo = sistemas.segredo_totp(uri)
        assert sistemas.codigo_totp(salvo, 119) == esperado and sistemas.restante_totp(salvo, 119) == 1
    assert sistemas.segredo_totp("otpauth://totp/eproc?secret=" + CHAVE) == CHAVE
    for uri in ("otpauth://hotp/teste?secret=" + CHAVE, "otpauth://totp/eproc?secret=" + CHAVE + "&period=0", "!"):
        assert not sistemas.validar_totp(uri)


def main_teste():
    with TemporaryDirectory() as dados:
        os.environ["VIAJUD_DADOS"] = dados
        from app import cripto, db, main, sistemas
        db.iniciar()
        vetores(sistemas)
        c = TestClient(main.app)
        c.post("/api/setup", json=dict(login="admin", nome="Teste", senha="123456"), headers=H).raise_for_status()

        def salvar(**dados):
            return c.post("/api/config/segredos", json=dados, headers=H)

        salvar(eproc_usuario="teste", eproc_senha=SENHA, eproc_totp=CHAVE).raise_for_status()
        assert salvar(eproc_senha="mudou", eproc_totp="invalida!").status_code == 400
        assert salvar(eproc_senha="mudou", eproc_url_login="http://sso.tjpr.jus.br/").status_code == 400
        assert cripto.segredo_ler("eproc_senha") == SENHA
        nav = sistemas.navegador("eproc")
        contagem = Counter()
        modo = "normal"
        ultima_senha = SENHA

        def responder(route):
            req = route.request
            url = urlsplit(req.url)
            dados = parse_qs(req.post_data or "")
            contagem[(req.method, url.path)] += 1
            if url.hostname == sistemas.HOSTS["eproc"] and url.path == "/eproc/":
                corpo = f"<script>location.replace('{SSO}/usuario')</script>"
            elif req.url == PAINEL:
                corpo = '<select id="selInfraUnidades"></select>'
            elif url.hostname != "sso.tjpr.jus.br":
                return route.abort()
            elif url.path == "/usuario":
                corpo = '<form method="post" action="/identificar"><input name="username"><button>Continuar</button></form>'
            elif url.path == "/identificar":
                assert dados == {"username": ["teste"]}
                corpo = ('<form method="post" action="/senha" id="kc-form-login"><input name="username" readonly value="teste">'
                         '<input type="password" hidden name="password" autocomplete="one-time-code">'
                         '<input id="password" type="text" oninput="this.form.elements.password[0].value=this.value">'
                         '<button id="kc-login">Entrar</button></form>')
            elif url.path == "/senha":
                assert dados["password"] == [ultima_senha]
                if modo == "senha":
                    corpo = "<p>Usuário ou senha inválidos</p>"
                else:
                    # Como no eproc (01/12/2026): a caixa "Não usar o 2FA neste dispositivo e navegador" no formulário do código.
                    corpo = ('<form method="post" action="/otp"><label>Código do autenticador'
                             '<input name="otp" type="password" autocomplete="one-time-code"></label>'
                             '<input type="checkbox" id="lembrar" name="lembrar_dispositivo" value="S">'
                             '<label for="lembrar">Não usar o 2FA neste dispositivo e navegador</label>'
                             '<button>Verificar</button></form>')
            elif url.path == "/otp":
                if modo == "codigo":
                    corpo = "<p>Código de autenticação inválido</p>"
                else:
                    assert dados.get("otp") == [sistemas.codigo_totp(CHAVE)]
                    assert dados.get("lembrar_dispositivo") == ["S"], dados      # o dispositivo fica confiável
                    # O formulário anterior continua visível até o redirecionamento do SSO.
                    corpo = ('<form action="/duplicado"><input name="otp" type="password"><button>Verificar</button></form>'
                             f"<script>setTimeout(() => location.replace('{PAINEL}'), 800)</script>")
            else:
                return route.fulfill(status=404)
            return route.fulfill(content_type="text/html; charset=UTF-8", body=corpo)

        def instalar():
            nav._abrir()
            nav.ctx.route("**/*", responder)

        nav._instalar = instalar
        try:
            nav.executar("instalar")
            testar = "/api/sistemas/eproc/testar"
            c.post(testar, headers=H).raise_for_status()
            assert nav.estado["logado"] and contagem["GET", "/eproc/"] == 1 and contagem["POST", "/otp"] == 1
            anterior = contagem.copy()
            salvar(eproc_senha=SENHA).raise_for_status()
            assert c.post(testar, headers=H).json()["info"]["pagina"] == "painel"
            assert contagem == anterior and not db.cfg_ler("eproc_renovar_sessao")
            db.cfg_gravar("eproc_url_inicio", PAINEL + "&hash=assinatura-antiga-ficticia")
            nav._reabrir = lambda: nav.page.goto("about:blank")
            nav.executar("reabrir")
            c.post(testar, headers=H).raise_for_status()
            assert contagem["GET", "/eproc/"] == 2
            for modo in ("senha", "codigo"):
                ultima_senha = " alterada " + modo
                salvar(eproc_senha=ultima_senha).raise_for_status()
                falha = c.post(testar, headers=H)
                esperado = "usuário ou a senha" if modo == "senha" else "autenticador"
                assert falha.status_code == 400 and esperado in falha.json()["detail"], falha.json()
                try:
                    nav.executar("listar")
                except sistemas.ErroSistema as e:
                    assert "último login" in str(e)
                else:
                    raise AssertionError("A recusa deveria suspender tentativas automáticas.")
            assert contagem["POST", "/senha"] == 4 and contagem["POST", "/otp"] == 3 and ("GET", "/duplicado") not in contagem
        finally:
            nav.executar("sair")
    print("eproc: redirecionamento, credenciais, TOTP, sessão, recusa e armazenamento verificados.")


if __name__ == "__main__":
    main_teste()
