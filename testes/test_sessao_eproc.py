"""Sessão e recuperação de erros do login no eproc (TJPR), com as páginas do SSO e do eproc simuladas no Chromium
(como test_login_eproc.py). Não acessa o tribunal.

Cobre: código recusado uma vez (vai o seguinte), renovação da sessão parada sem novo login, sessão que caiu
(percebida na renovação e reconectada sozinha), sessão guardada ao fechar o navegador e portal fora do ar (sem
senha, sem suspensão).
"""
import os
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
SSO = "https://sso.tjpr.jus.br"
PORTAL = "https://eproc1g.tjpr.jus.br"
PAINEL = PORTAL + "/eproc/controlador.php?acao=painel_adv_listar&hash=abc"
CHAVE = "JBSWY3DPEHPK3PXP"
SENHA = "senha de teste"


def main_teste():
    with TemporaryDirectory() as dados:
        os.environ["VIAJUD_DADOS"] = dados
        from app import cripto, db, sistemas
        from app.config import PERFIS
        db.iniciar()
        cripto.segredo_gravar("eproc_usuario", "teste")
        cripto.segredo_gravar("eproc_senha", SENHA)
        cripto.segredo_gravar("eproc_totp", CHAVE)
        nav = sistemas.navegador("eproc")
        contagem = Counter()
        # A sessão do eproc é o cookie PHPSESSID (de sessão, sem validade), emitido na volta do SSO.
        estado = {"token": None, "emitir": False, "seq": 0, "recusar_codigo": False, "fora_do_ar": False}

        def sessao_valida(req):
            return bool(estado["token"]) and f"PHPSESSID={estado['token']}" in req.all_headers().get("cookie", "")

        def responder(route):
            req = route.request
            url = urlsplit(req.url)
            campos = parse_qs(req.post_data or "")
            contagem[(req.method, url.path)] += 1
            cabecalhos = {}
            if estado["fora_do_ar"] and url.hostname == sistemas.HOSTS["eproc"]:
                return route.fulfill(status=503, content_type="text/html; charset=UTF-8",
                                     body="<h1>503 Service Unavailable</h1>")
            if url.hostname == sistemas.HOSTS["eproc"] and url.path == "/eproc/":
                logado = estado["emitir"] or sessao_valida(req)
                corpo = f"<script>location.replace('{PAINEL if logado else SSO + '/usuario'}')</script>"
            elif url.hostname == sistemas.HOSTS["eproc"] and url.path == "/eproc/controlador.php":
                if estado["emitir"]:
                    estado["emitir"] = False
                    cabecalhos["set-cookie"] = f"PHPSESSID={estado['token']}; Path=/; Secure; HttpOnly"
                    logado = True
                else:
                    logado = sessao_valida(req)
                corpo = ('<select id="selInfraUnidades"></select><p>Painel do advogado</p>' if logado
                         else f"<script>location.replace('{SSO}/usuario')</script>")
            elif url.hostname != "sso.tjpr.jus.br":
                return route.abort()
            elif url.path == "/usuario":
                corpo = '<form method="post" action="/identificar"><input name="username"><button>Continuar</button></form>'
            elif url.path == "/identificar":
                corpo = ('<form method="post" action="/senha" id="kc-form-login"><input name="username" readonly value="teste">'
                         '<input type="password" hidden name="password" autocomplete="one-time-code">'
                         '<input id="password" type="text" oninput="this.form.elements.password[0].value=this.value">'
                         '<button id="kc-login">Entrar</button></form>')
            elif url.path == "/senha":
                assert campos["password"] == [SENHA], campos
                corpo = ('<form method="post" action="/otp"><label>Código do autenticador'
                         '<input name="otp" type="password" autocomplete="one-time-code"></label><button>Verificar</button></form>')
            elif url.path == "/otp":
                if estado["recusar_codigo"]:
                    estado["recusar_codigo"] = False
                    corpo = ('<p>Código de autenticação inválido.</p><form method="post" action="/otp"><label>Código do '
                             'autenticador<input name="otp" type="password" autocomplete="one-time-code"></label>'
                             '<button>Verificar</button></form>')
                else:
                    estado["seq"] += 1
                    estado.update(token=f"s{estado['seq']}", emitir=True)
                    corpo = f"<script>setTimeout(() => location.replace('{PAINEL}'), 300)</script>"
            else:
                return route.fulfill(status=404)
            return route.fulfill(content_type="text/html; charset=UTF-8", body=corpo, headers=cabecalhos)

        # Cada Chromium novo (reabertura, reciclagem) recebe as páginas simuladas.
        abrir_real = nav._abrir

        def abrir_com_rotas():
            novo = nav.ctx is None or nav._fechado()
            abrir_real()
            if novo:
                nav.ctx.route("**/*", responder)

        nav._abrir = abrir_com_rotas
        nav._manter = lambda: (nav._manter_sessao(), dict(nav.estado))[1]
        try:
            # 1. código recusado uma vez: vai o seguinte e o login conclui
            estado["recusar_codigo"] = True
            r = nav.executar("testar", timeout=300)
            assert r["info"].get("pagina") == "painel" and contagem["POST", "/otp"] == 2, (r, contagem)
            print("ok    código recusado uma vez: o seguinte foi aceito")

            # 2. sessão parada: a renovação recarrega a lista do painel, sem novo login
            senhas = contagem["POST", "/senha"]
            painel = contagem["GET", "/eproc/controlador.php"]
            e = nav.executar("manter", timeout=120)
            assert e["logado"] and contagem["POST", "/senha"] == senhas, (e, contagem)
            assert contagem["GET", "/eproc/controlador.php"] == painel + 1, contagem
            print("ok    sessão parada renovada sem novo login")

            # 3. sessão que caiu: a renovação percebe e refaz o login sozinha
            estado["token"] = None
            e = nav.executar("manter", timeout=300)
            assert e["logado"] and contagem["POST", "/senha"] == senhas + 1 and e["reconexoes"] >= 1, (e, contagem)
            print("ok    sessão caída percebida na renovação e reconectada sozinha")

            # 4. sessão guardada: fechar e reabrir o navegador mantém o acesso (o eproc continua logado)
            nav.executar("sair")
            assert (PERFIS / "eproc.sessao").is_file(), "a sessão do eproc não foi guardada"
            r = nav.executar("testar", timeout=300)
            assert r["info"].get("logado") and contagem["POST", "/senha"] == senhas + 1, (r, contagem)
            # sem a sessão guardada, o Chromium perde o cookie de sessão ao fechar: aí o login é refeito
            nav.executar("sair")
            (PERFIS / "eproc.sessao").unlink()
            r = nav.executar("testar", timeout=300)
            assert r["info"].get("logado") and contagem["POST", "/senha"] == senhas + 2, (r, contagem)
            print("ok    sessão guardada ao fechar e reabrir o navegador")

            # 5. portal fora do ar: não digita a senha nem suspende o login
            senhas = contagem["POST", "/senha"]
            estado.update(token=None, fora_do_ar=True)
            nav.executar("sair")
            (PERFIS / "eproc.sessao").unlink(missing_ok=True)
            try:
                nav.executar("testar", timeout=300)
                raise AssertionError("com o portal fora do ar, o login deveria falhar")
            except sistemas.ErroSistema as erro:
                assert "fora do ar" in str(erro) and "tenta de novo sozinho" in str(erro), str(erro)
            assert contagem["POST", "/senha"] == senhas and sistemas.suspensao("eproc") is None, contagem
            estado["fora_do_ar"] = False
            r = nav.executar("testar", timeout=300)
            assert r["info"].get("logado"), r
            print("ok    portal fora do ar: sem senha e sem suspensão; volta quando o portal volta")
        finally:
            nav.executar("sair")
    print("sessão do eproc: todos os testes passaram")


if __name__ == "__main__":
    main_teste()
