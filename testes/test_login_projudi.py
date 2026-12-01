"""Login automático no Projudi contra um Projudi FALSO que imita o fluxo atual do TJPR (nov/2026):
página inicial com os cartões de "Acesso ao Sistema" → cartão "Advogados, Partes…" → login do SSO (Keycloak,
em outra origem, dentro do quadro) com CPF/CNPJ, senha e "Mantenha-me conectado" → código de uso único (TOTP)
→ volta ao Projudi → "Selecione o Perfil de Usuário" (Advogado ou Gerente do escritório) → Mesa do Advogado →
aba Intimações. Também cobre a sessão aberta no perfil de Gerente (troca pelo atalho do cabeçalho ou por login novo).
Não acessa o tribunal.

Uso: VIAJUD_DADOS=/tmp/viajud_teste_login python3 testes/test_login_projudi.py
"""
import base64
import hashlib
import hmac
import os
import shutil
import socket
import struct
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ.setdefault("VIAJUD_DADOS", "/tmp/viajud_teste_login")
shutil.rmtree(os.environ["VIAJUD_DADOS"], ignore_errors=True)

from app import cripto, db, sistemas  # noqa: E402

USUARIO, SENHA, SEGREDO = "12345678900", "senha-teste", "JBSWY3DPEHPK3PXP"
REGISTRO = []
CODIGOS_USADOS = set()
OPCOES = {"atalho_troca": True}


def _livre():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


PORTA = _livre()
PROJUDI = f"http://127.0.0.1:{PORTA}"        # o Projudi e o SSO ficam em origens diferentes, como no TJPR
SSO = f"http://localhost:{PORTA}"


def _codigo(instante):
    chave = base64.b32decode(SEGREDO)
    h = hmac.new(chave, struct.pack(">Q", int(instante // 30)), hashlib.sha1).digest()
    o = h[-1] & 15
    return "%06d" % ((int.from_bytes(h[o:o + 4], "big") & 0x7FFFFFFF) % 1000000)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _html(self, corpo, cookie=None):
        dados = f"<!DOCTYPE html><html><head><meta charset='utf-8'></head><body>{corpo}</body></html>".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        if cookie:
            self.send_header("Set-Cookie", cookie + "; Path=/")
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def _ir(self, destino, cookie=None):
        self.send_response(303)
        self.send_header("Location", destino)
        for c in ([cookie] if isinstance(cookie, str) else (cookie or [])):
            self.send_header("Set-Cookie", c + "; Path=/")
        self.end_headers()

    def _perfil(self):
        c = self.headers.get("Cookie", "")
        return "ger" if "perfil=ger" in c else "adv"

    def _cabecalho(self, atribuicao, atalho):
        icone = ('<a href="/projudi/usuario/trocarPerfil.do" title="Alternar perfil"><img alt="Perfis" '
                 'src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" width="16" height="16"></a>') if atalho else ""
        return (f"<div class='usuario'>Usuário: FULANO DE TAL &nbsp; Atribuição: {atribuicao} {icone} &nbsp; "
                f"Data: 20/11/2026 01:20 &nbsp; Expira em: 59 min</div>")

    def _logado(self):
        return "sessao=ok" in self.headers.get("Cookie", "")

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        REGISTRO.append(("GET", self.headers.get("Host"), u.path, u.query))
        if u.path == "/projudi/":
            if not self._logado():
                principal = "/projudi/home.do?r=0.1"
            elif self._perfil() == "ger":
                principal = "/projudi/usuario/gerencia.do"
            else:
                principal = "/projudi/usuario/mesaAdvogado.do"
            dados = (f"<!DOCTYPE html><html><frameset rows='45,*'><frame src='/projudi/cabecalho-oid.jsp'>"
                     f"<frame name='userMainFrame' src='{principal}'></frameset></html>").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(dados)))
            self.end_headers()
            return self.wfile.write(dados)
        if u.path == "/projudi/cabecalho-oid.jsp":
            return self._html("<b>Projudi - Processo Eletrônico do Judiciário do Paraná</b>")
        if u.path == "/projudi/home.do":
            return self._html("""<h2>Acesso ao Sistema</h2><ul>
              <li class="interno" onclick="document.location.href='/projudi/tjpr/autenticacao.do?_tj=111';">
                <h3>Magistrados, Servidores,</h3><p>Estagiários e demais usuários que possuem conta do TJPR.</p></li>
              <li class="externo" onclick="document.location.href='/projudi/autenticacao.do?_tj=222';">
                <h3>Advogados, Partes,</h3><p>Membros do MP, Peritos e demais usuários externos ao TJPR.</p>
                <p>Use o CPF ou CNPJ e senha do Projudi.</p></li>
              <li class="certificado"><h3>Certificado Digital</h3></li></ul>""")
        if u.path == "/projudi/sessao.do" and q.get("code") == "ok":
            return self._ir("/projudi/autenticacao.do?perfis=1", "sessao=perfil")
        if u.path == "/projudi/autenticacao.do" and q.get("perfis") == "1":
            return self._html("""<h3>Perfis vinculados ao CPF/CNPJ 123.456.789-00</h3>
              <h2>Selecione o Perfil de Usuário do Projudi:</h2>Buscar: <input type="text" placeholder="Nome do Perfil ou Login">
              <table><tr><th colspan="3">Perfis Ativos</th></tr>
                <tr onclick="location.href='/projudi/perfil.do?p=ger'"><td>Gerente de Procuradoria/Defensoria/Escritório de Advocacia</td><td>12345678900.ger</td><td>FULANO</td></tr>
                <tr onclick="location.href='/projudi/perfil.do?p=adv'"><td>Advogado</td><td>PR12345</td><td>FULANO</td></tr>
              </table><p>Estão listados todos os perfis vinculados ao CPF que possuem a mesma senha.</p>""")
        if u.path == "/projudi/perfil.do":
            if q.get("p") == "adv":
                return self._ir("/projudi/usuario/mesaAdvogado.do", ["sessao=ok", "perfil=adv"])
            return self._ir("/projudi/usuario/gerencia.do", ["sessao=ok", "perfil=ger"])
        if u.path == "/projudi/usuario/trocarPerfil.do":
            return self._ir("/projudi/autenticacao.do?perfis=1")
        if u.path == "/projudi/usuario/gerencia.do":
            if not self._logado():
                return self._ir("/projudi/home.do")
            return self._html(self._cabecalho("Gerente de Procuradoria/Defensoria/Escritório de Advocacia "
                                              "(12345678900.ger)", OPCOES["atalho_troca"]) +
                              "<h2>Gerência do escritório</h2>")
        if u.path == "/projudi/tjpr/autenticacao.do":
            return self._html("<p>Login da intranet do TJPR (não é para advogados).</p>")
        if u.path == "/projudi/autenticacao.do":
            if q.get("code") == "ok":         # volta do SSO; a sessão nasce num segundo passo, no próprio Projudi
                return self._html("<script>location.replace('/projudi/sessao.do?code=ok')</script>")
            if self._logado():
                return self._ir("/projudi/usuario/mesaAdvogado.do")
            volta = quote(f"{PROJUDI}/projudi/autenticacao.do?_tj={q.get('_tj', '')}", safe="")
            return self._ir(f"{SSO}/auth/realms/projudi/protocol/openid-connect/auth?redirect_uri={volta}")
        if u.path == "/auth/realms/projudi/protocol/openid-connect/auth":
            return self._html(f"""<h1>Entrar na sua conta</h1>
              <form id="kc-form-login" method="post" action="/auth/realms/projudi/login-actions/authenticate">
                <label for="username">CPF/CNPJ</label><input id="username" name="username" type="text" autocomplete="username">
                <label for="password">Senha</label><input id="password" name="password" type="password" autocomplete="current-password">
                <button type="button" aria-label="Mostrar senha">👁</button>
                <div><label><input id="rememberMe" name="rememberMe" type="checkbox"> Mantenha-me conectado</label></div>
                <input type="hidden" name="volta" value="{q.get('redirect_uri', '')}">
                <input class="btn" name="login" id="kc-login" type="submit" value="Entrar"></form>
              <a href="#">Esqueceu sua senha?</a>""")
        if u.path == "/auth/realms/projudi/login-actions/otp":
            return self._html(f"""<h1>Entrar na sua conta</h1>
              <form id="kc-otp-login-form" method="post" action="/auth/realms/projudi/login-actions/otp">
                <label for="otp-1">Código de uso único</label>
                <input id="otp" name="otp" type="hidden">
                <div>{''.join(f'<input class="otp-digito" id="otp-{i}" type="text" inputmode="numeric" maxlength="1" '
                              f'autocomplete="one-time-code">' for i in range(1, 7))}</div>
                <input type="hidden" name="volta" value="{q.get('volta', '')}">
                <input class="btn" name="login" id="kc-login" type="submit" value="Entrar"></form>
              <script>  // como no TJPR: um dígito por caixa, o foco avança e o formulário vai sozinho no 6º dígito
                const cx = [...document.querySelectorAll('.otp-digito')];
                cx.forEach((c, i) => c.addEventListener('input', () => {{
                  c.value = c.value.replace(/\\D/g, '').slice(-1);
                  if (c.value && i < cx.length - 1) cx[i + 1].focus();
                  const cod = cx.map((x) => x.value).join('');
                  document.getElementById('otp').value = cod;
                  if (cod.length === 6) setTimeout(() => document.getElementById('kc-otp-login-form').submit(), 50);
                }}));
                cx[0].focus();
              </script>""")
        if u.path == "/projudi/usuario/mesaAdvogado.do":
            if not self._logado():
                return self._ir("/projudi/home.do")
            if self._perfil() == "ger":
                return self._ir("/projudi/usuario/gerencia.do")
            aba = ("<form name='mesaAdvogadoForm'><input type='hidden' name='lidas' value='false'></form>"
                   "<p>Intimações aguardando ciência</p>") if q.get("aba") == "intimacoes" else "<p>Processos ativos: 10</p>"
            return self._html(self._cabecalho("Advogado (PR12345)", True) +
                              "<h2>Mesa do(a) Advogado Particular/Sociedade de Advogados</h2><ul>"
                              "<li id='tabItemprefix0'>Processos</li>"
                              "<li id='tabItemprefix1' onclick=\"location.href='/projudi/usuario/mesaAdvogado.do?aba=intimacoes'\">"
                              "Intimações</li></ul>" + aba)
        self._html("não encontrado")

    def do_POST(self):
        tam = int(self.headers.get("Content-Length", "0"))
        campos = {k: v[0] for k, v in parse_qs(self.rfile.read(tam).decode()).items()}
        u = urlparse(self.path)
        REGISTRO.append(("POST", u.path, sorted(campos)))
        if u.path == "/auth/realms/projudi/login-actions/authenticate":
            if campos.get("username") == USUARIO and campos.get("password") == SENHA:
                return self._ir(f"/auth/realms/projudi/login-actions/otp?volta={quote(campos.get('volta', ''), safe='')}")
            return self._html("<h1>Entrar na sua conta</h1><div class='alert-error'>Nome de usuário ou senha inválidos.</div>"
                              "<form><input id='username' name='username' type='text'>"
                              "<input id='password' name='password' type='password'></form>")
        if u.path == "/auth/realms/projudi/login-actions/otp":
            codigo = campos.get("otp", "")
            # Como o Keycloak do TJPR: o código vale uma vez só. Um segundo envio do mesmo código (o clique em
            # "Entrar" depois de o formulário ter ido sozinho no 6º dígito) volta com "Código autenticador inválido".
            if codigo not in CODIGOS_USADOS and any(_codigo(time.time() + d) == codigo for d in (-30, 0, 30)):
                CODIGOS_USADOS.add(codigo)
                volta = campos.get("volta", "")
                return self._ir(volta + ("&" if "?" in volta else "?") + "code=ok")
            return self._html("<div class='alert-error'>Código autenticador inválido.</div>")
        self._html("não encontrado")


def main_teste():
    srv = ThreadingHTTPServer(("127.0.0.1", PORTA), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    db.iniciar()
    sistemas.HOSTS["projudi"] = "127.0.0.1"
    db.cfg_gravar("projudi_url_login", f"{PROJUDI}/projudi/")
    cripto.segredo_gravar("projudi_usuario", USUARIO)
    cripto.segredo_gravar("projudi_totp", SEGREDO)
    nav = sistemas.navegador("projudi")
    try:
        # senha errada: para e não tenta de novo sozinho (para não bloquear a conta)
        cripto.segredo_gravar("projudi_senha", "errada")
        try:
            nav.executar("testar", timeout=180)
            raise AssertionError("o login com a senha errada deveria falhar")
        except sistemas.ErroSistema as e:
            assert "recusou" in str(e), str(e)
        assert sum(1 for r in REGISTRO if r[0] == "POST" and r[1].endswith("/authenticate")) == 1, REGISTRO
        assert not any(r[0] == "GET" and r[2] == "/projudi/tjpr/autenticacao.do" for r in REGISTRO), \
            "entrou pelo cartão dos magistrados"

        cripto.segredo_gravar("projudi_senha", SENHA)
        sistemas.credenciais_alteradas("projudi")
        nav.executar("sair")
        r = nav.executar("testar", timeout=180)
        assert r["info"].get("logado") and r["info"].get("pagina") == "mesa", r
        posts = [x for x in REGISTRO if x[0] == "POST"]
        login = [x for x in posts if x[1].endswith("/authenticate")][-1]
        assert "rememberMe" in login[2], f"'Mantenha-me conectado' não foi marcado: {login}"
        assert any(x[1].endswith("/otp") for x in posts), "o código 2FA não foi enviado"
        perfis = [x for x in REGISTRO if x[0] == "GET" and x[2] == "/projudi/perfil.do"]
        assert perfis, "o perfil não foi escolhido"
        assert all(x[3] == "p=adv" for x in perfis), f"escolheu o perfil errado: {perfis}"
        assert r["info"].get("atribuicao", "").startswith("Advogado"), r
        assert r["info"].get("aba_intimacoes"), f"a aba Intimações não ficou aberta: {r}"

        # sessão guardada no perfil: o próximo uso não faz login de novo
        antes = len([x for x in REGISTRO if x[0] == "POST"])
        r = nav.executar("testar", timeout=180)
        assert r["info"].get("pagina") == "mesa" and r["info"].get("aba_intimacoes"), r
        assert len([x for x in REGISTRO if x[0] == "POST"]) == antes, "fez login de novo sem precisar"

        # sessão aberta no perfil de Gerente: volta para Advogado pelo atalho do cabeçalho, sem novo login
        def ir_gerente():
            nav.page.goto(f"{PROJUDI}/projudi/perfil.do?p=ger", wait_until="domcontentloaded")
            nav.page.goto(f"{PROJUDI}/projudi/", wait_until="load")      # o Projudi abre em frameset
            return {"ok": True}
        nav._ir_gerente = ir_gerente
        nav.executar("ir_gerente")
        REGISTRO.clear()
        r = nav.executar("testar", timeout=180)
        assert r["info"].get("atribuicao", "").startswith("Advogado") and r["info"].get("aba_intimacoes"), r
        assert any(x[0] == "GET" and x[2] == "/projudi/usuario/trocarPerfil.do" for x in REGISTRO), "não usou o atalho"
        assert not any(x[0] == "POST" for x in REGISTRO), "fez login de novo em vez de trocar o perfil"

        # perfil de Gerente sem o atalho: login novo, escolhendo Advogado
        OPCOES["atalho_troca"] = False
        nav.executar("ir_gerente")
        REGISTRO.clear()
        r = nav.executar("testar", timeout=180)
        assert r["info"].get("atribuicao", "").startswith("Advogado") and r["info"].get("aba_intimacoes"), r
        assert any(x[0] == "POST" and x[1].endswith("/authenticate") for x in REGISTRO), "deveria ter feito login novo"
        assert [x[3] for x in REGISTRO if x[0] == "GET" and x[2] == "/projudi/perfil.do"] == ["p=adv"], REGISTRO
    finally:
        nav.executar("sair")
        srv.shutdown()
    print("login do Projudi: todos os testes passaram")


if __name__ == "__main__":
    main_teste()
