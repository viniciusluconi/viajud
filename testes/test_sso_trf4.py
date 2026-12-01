"""Login no eproc da JFPR pelo SSO do TRF4, com as páginas simuladas no Chromium.

Reproduz o caminho visto na tela real (24/11/2026): eproc.jfpr.jus.br → login único do CNJ (sso.cloud.pje.jus.br)
→ SSO do TRF4 (eproc-sso.trf4.jus.br), um Keycloak com a senha num campo mascarado; depois, o código do
autenticador em seis caixas, que o próprio formulário envia no último dígito. Como no Keycloak, cada código vale
uma vez só: um segundo envio (o clique em "Entrar" depois do envio automático, ou um novo login nos mesmos 30
segundos) volta com "Código autenticador inválido".
"""
import os
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
S = "eproc_jfpr"
EPROC = "https://eproc.jfpr.jus.br"
PDPJ = "https://sso.cloud.pje.jus.br"
TRF4 = "https://eproc-sso.trf4.jus.br"
PAINEL = EPROC + "/eprocV2/controlador.php?acao=painel_adv_listar"
CHAVE = "JBSWY3DPEHPK3PXP"
H = {"X-VIAJUD": "1"}

CAIXAS = """<form id="kc-otp-login-form" method="post" action="/realms/eproc/login-actions/otp">
  <label>Código de uso único</label><input id="otp" name="otp" type="hidden">
  <div>{caixas}</div><input class="btn" name="login" id="kc-login" type="submit" value="Entrar"></form>
<script>
  const cx = [...document.querySelectorAll('.otp-digito')];
  cx.forEach((c, i) => c.addEventListener('input', () => {{
    c.value = c.value.replace(/\\D/g, '').slice(-1);
    if (c.value && i < cx.length - 1) cx[i + 1].focus();
    const cod = cx.map((x) => x.value).join('');
    document.getElementById('otp').value = cod;
    if (cod.length === 6) setTimeout(() => document.getElementById('kc-otp-login-form').submit(), 50);
  }}));
  cx[0].focus();
</script>""".format(caixas="".join(f'<input class="otp-digito" id="otp-{i}" type="text" inputmode="numeric" '
                                  f'maxlength="1" autocomplete="one-time-code">' for i in range(1, 7)))


def main_teste():
    with TemporaryDirectory() as dados:
        os.environ["VIAJUD_DADOS"] = dados
        from app import db, main, sistemas
        db.iniciar()
        c = TestClient(main.app)
        c.post("/api/setup", json=dict(login="admin", nome="Teste", senha="123456"), headers=H).raise_for_status()
        c.post("/api/config/segredos", headers=H,
               json={f"{S}_usuario": "PR000000", f"{S}_senha": "senha-jf", f"{S}_totp": CHAVE}).raise_for_status()
        nav = sistemas.navegador(S)
        contagem = Counter()
        usados = set()
        recusados = []
        inesperados = []

        def responder(route):
            req = route.request
            url = urlsplit(req.url)
            dados = parse_qs(req.post_data or "")
            contagem[(req.method, url.hostname, url.path)] += 1
            if url.hostname == "eproc.jfpr.jus.br" and url.path == "/eprocV2/" :
                corpo = f"<script>location.replace('{PDPJ}/auth/realms/pje/broker/trf4/login')</script>"
            elif req.url == PAINEL:
                corpo = '<select id="selInfraUnidades"></select><p>Painel do Advogado</p>'
            elif url.hostname == "sso.cloud.pje.jus.br":
                corpo = f"<script>location.replace('{TRF4}/realms/eproc/protocol/openid-connect/auth')</script>"
            elif url.hostname != "eproc-sso.trf4.jus.br":
                inesperados.append(req.url)
                return route.abort()
            elif url.path == "/realms/eproc/protocol/openid-connect/auth":
                # Como a tela real: senha num campo de texto mascarado que copia para o "password" oculto.
                corpo = ('<form id="kc-form-login" method="post" action="/realms/eproc/login-actions/authenticate">'
                         '<label>Usuário</label><input id="username" name="username" type="text">'
                         '<input type="password" style="display: none;" name="password" autocomplete="one-time-code">'
                         '<label>Senha</label><input id="password" class="masked" type="text" '
                         'oninput="this.form.querySelector(\'input[name=password]\').value=this.value">'
                         '<input name="login" id="kc-login" type="submit" value="Entrar"></form>')
            elif url.path == "/realms/eproc/login-actions/authenticate":
                assert dados.get("username") == ["PR000000"] and dados.get("password") == ["senha-jf"], dados
                corpo = CAIXAS
            elif url.path == "/realms/eproc/login-actions/otp":
                codigo = (dados.get("otp") or [""])[0]
                valido = any(sistemas.codigo_totp(CHAVE, __import__("time").time() + d) == codigo for d in (-30, 0, 30))
                if valido and codigo not in usados:
                    usados.add(codigo)
                    # Redireciona por script: um 302 de route.fulfill é seguido direto na rede, fora da simulação.
                    return route.fulfill(content_type="text/html; charset=UTF-8",
                                         body=f"<script>location.replace('{PAINEL}')</script>")
                recusados.append(codigo)
                corpo = "<p>Código autenticador inválido.</p>" + CAIXAS
            else:
                return route.fulfill(status=404)
            return route.fulfill(content_type="text/html; charset=UTF-8", body=corpo)

        def instalar():
            nav._abrir()
            nav.ctx.route("**/*", responder)

        nav._instalar = instalar
        try:
            nav.executar("instalar")
            testar = f"/api/sistemas/{S}/testar"
            r = c.post(testar, headers=H)
            assert r.is_success, (r.text, nav.page.url, inesperados, sorted(contagem))
            assert nav.estado["logado"], nav.estado
            otp = ("POST", "eproc-sso.trf4.jus.br", "/realms/eproc/login-actions/otp")
            assert contagem[otp] == 1, contagem               # um envio só: sem o clique depois do envio automático
            assert not recusados, recusados

            # Credenciais salvas de novo: login novo logo em seguida, que precisa de um código ainda não usado.
            c.post("/api/config/segredos", headers=H, json={f"{S}_senha": "senha-jf"}).raise_for_status()
            db.cfg_gravar(f"{S}_renovar_sessao", "forcar")
            r = c.post(testar, headers=H)
            assert r.is_success, r.text
            assert contagem[otp] == 2 and len(usados) == 2 and not recusados, (contagem, recusados)
            assert not inesperados, inesperados
        finally:
            nav.executar("sair")
    print("JFPR pelo SSO do TRF4: senha mascarada, código em caixas sem envio duplicado e sem reuso verificados.")


if __name__ == "__main__":
    main_teste()
