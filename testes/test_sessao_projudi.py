"""Sessão e recuperação de erros do login, contra um Projudi FALSO (o mesmo fluxo de test_login_projudi.py: cartões de
acesso → SSO com senha e código de uso único em caixas → perfil Advogado → Mesa → aba Intimações). Não acessa o tribunal.

Cobre:
- relógio do servidor fora de hora: o código TOTP sai pelo relógio do tribunal (cabeçalho Date) e é aceito;
- sessão guardada: fechar e reabrir o navegador não pede login de novo (os cookies de sessão voltam);
- sessão que cai com o navegador parado: a renovação percebe e refaz o login sozinha;
- sessão que cai no meio de uma leitura: a leitura refaz o login e é repetida uma vez;
- código recusado uma vez: vai o código seguinte e o login conclui;
- código recusado duas vezes: o login para, a suspensão fica no banco (vale depois de reiniciar o serviço) e nenhuma
  tentativa automática é feita até o cadastro mudar;
- tribunal em manutenção: não digita a senha, não suspende o login e explica que tenta de novo mais tarde;
- página desconhecida repetida: a espera cresce (10 min, 30 min, 2 h) até parar de tentar sozinho.

Uso: VIAJUD_DADOS=/tmp/viajud_teste_sessao python3 testes/test_sessao_projudi.py
"""
import base64
import email.utils
import hashlib
import hmac
import os
import secrets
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
os.environ.setdefault("VIAJUD_DADOS", "/tmp/viajud_teste_sessao")
shutil.rmtree(os.environ["VIAJUD_DADOS"], ignore_errors=True)

from app import cripto, db, sistemas  # noqa: E402
from app.config import PERFIS  # noqa: E402

USUARIO, SENHA, SEGREDO = "12345678900", "senha-teste", "JBSWY3DPEHPK3PXP"
OUTRO_SEGREDO = "KRUGS4ZANFZSAYJA"
RELOGIO = 95                  # o relógio do "tribunal" está 95 s à frente do servidor (três códigos adiante)
REGISTRO = []
CODIGOS_USADOS = set()
SESSOES = set()               # sessões válidas no "tribunal"
OPCOES = {"recusar_proximo_codigo": False, "manutencao": False}


def _livre():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


PORTA = _livre()
PROJUDI = f"http://127.0.0.1:{PORTA}"
SSO = f"http://localhost:{PORTA}"


def _codigo(instante):
    chave = base64.b32decode(SEGREDO)
    h = hmac.new(chave, struct.pack(">Q", int(instante // 30)), hashlib.sha1).digest()
    o = h[-1] & 15
    return "%06d" % ((int.from_bytes(h[o:o + 4], "big") & 0x7FFFFFFF) % 1000000)


def _pagina_otp(volta, erro=""):
    aviso = f"<div class='alert-error'>{erro}</div>" if erro else ""
    caixas = "".join(f'<input class="otp-digito" id="otp-{i}" type="text" inputmode="numeric" maxlength="1" '
                     f'autocomplete="one-time-code">' for i in range(1, 7))
    return f"""<h1>Entrar na sua conta</h1>{aviso}
      <form id="kc-otp-login-form" method="post" action="/auth/realms/projudi/login-actions/otp">
        <label for="otp-1">Código de uso único</label><input id="otp" name="otp" type="hidden">
        <div>{caixas}</div><input type="hidden" name="volta" value="{volta}">
        <input class="btn" name="login" id="kc-login" type="submit" value="Entrar"></form>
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
      </script>"""


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def date_time_string(self, timestamp=None):          # o cabeçalho Date vem com o relógio do "tribunal"
        return email.utils.formatdate((timestamp or time.time()) + RELOGIO, usegmt=True)

    def _html(self, corpo, cookie=None, status=200):
        dados = f"<!DOCTYPE html><html><head><meta charset='utf-8'></head><body>{corpo}</body></html>".encode()
        self.send_response(status)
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

    def _sessao(self):
        for parte in self.headers.get("Cookie", "").split(";"):
            nome, _, valor = parte.strip().partition("=")
            if nome == "sessao":
                return valor
        return ""

    def _logado(self):
        return self._sessao() in SESSOES

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        REGISTRO.append(("GET", self.headers.get("Host"), u.path, u.query))
        if OPCOES["manutencao"] and u.path.startswith("/projudi"):
            return self._html("<h2>Sistema em manutenção</h2><p>O Projudi está temporariamente indisponível. "
                              "Tente novamente mais tarde.</p>", status=503)
        if u.path == "/projudi/":
            principal = "/projudi/usuario/mesaAdvogado.do" if self._logado() else "/projudi/home.do?r=0.1"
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
            return self._html("""<h2>Acesso ao Sistema</h2><p>Aviso: no dia 20/12 o sistema ficará indisponível para
              manutenção programada.</p><ul>
              <li class="externo" onclick="document.location.href='/projudi/autenticacao.do?_tj=222';">
                <h3>Advogados, Partes,</h3><p>Use o CPF ou CNPJ e senha do Projudi.</p></li></ul>""")
        if u.path == "/projudi/sessao.do" and q.get("code") == "ok":
            return self._ir("/projudi/autenticacao.do?perfis=1", "sessao=perfil")
        if u.path == "/projudi/autenticacao.do" and q.get("perfis") == "1":
            return self._html("""<h2>Selecione o Perfil de Usuário do Projudi:</h2>
              <table><tr><th colspan="3">Perfis Ativos</th></tr>
                <tr onclick="location.href='/projudi/perfil.do?p=adv'"><td>Advogado</td><td>PR12345</td><td>FULANO</td></tr>
              </table>""")
        if u.path == "/projudi/perfil.do":
            nova = secrets.token_hex(8)
            SESSOES.add(nova)
            return self._ir("/projudi/usuario/mesaAdvogado.do", f"sessao={nova}")
        if u.path == "/projudi/autenticacao.do":
            if q.get("code") == "ok":
                return self._html("<script>location.replace('/projudi/sessao.do?code=ok')</script>")
            if self._logado():
                return self._ir("/projudi/usuario/mesaAdvogado.do")
            volta = quote(f"{PROJUDI}/projudi/autenticacao.do?_tj={q.get('_tj', '')}", safe="")
            return self._ir(f"{SSO}/auth/realms/projudi/protocol/openid-connect/auth?redirect_uri={volta}")
        if u.path == "/auth/realms/projudi/protocol/openid-connect/auth":
            return self._html(f"""<h1>Entrar na sua conta</h1>
              <form id="kc-form-login" method="post" action="/auth/realms/projudi/login-actions/authenticate">
                <label for="username">CPF/CNPJ</label><input id="username" name="username" type="text">
                <label for="password">Senha</label><input id="password" name="password" type="password">
                <div><label><input id="rememberMe" name="rememberMe" type="checkbox"> Mantenha-me conectado</label></div>
                <input type="hidden" name="volta" value="{q.get('redirect_uri', '')}">
                <input class="btn" name="login" id="kc-login" type="submit" value="Entrar"></form>""")
        if u.path == "/auth/realms/projudi/login-actions/otp":
            return self._html(_pagina_otp(q.get("volta", "")))
        if u.path == "/projudi/usuario/mesaAdvogado.do":
            if not self._logado():
                return self._ir("/projudi/home.do")
            aba = ("<form name='mesaAdvogadoForm'><input type='hidden' name='lidas' value='false'></form>"
                   "<p>Intimações aguardando ciência</p>") if q.get("aba") == "intimacoes" else "<p>Processos ativos: 10</p>"
            return self._html("<div><a href='/projudi/usuario/mesaAdvogado.do'>Início</a></div>"
                              "<div class='usuario'>Usuário: FULANO DE TAL &nbsp; Atribuição: Advogado (PR12345) &nbsp; "
                              "Data: 20/11/2026 01:20 &nbsp; Expira em: 59 min</div>"
                              "<h2>Mesa do(a) Advogado Particular/Sociedade de Advogados</h2><ul>"
                              "<li id='tabItemprefix0'>Processos</li>"
                              "<li id='tabItemprefix1' onclick=\"location.href='/projudi/usuario/mesaAdvogado.do?aba=intimacoes'\">"
                              "Intimações</li></ul>" + aba)
        self._html("não encontrado", status=404)

    def do_POST(self):
        tam = int(self.headers.get("Content-Length", "0"))
        campos = {k: v[0] for k, v in parse_qs(self.rfile.read(tam).decode()).items()}
        u = urlparse(self.path)
        REGISTRO.append(("POST", u.path, sorted(campos)))
        if u.path == "/auth/realms/projudi/login-actions/authenticate":
            if campos.get("username") == USUARIO and campos.get("password") == SENHA:
                return self._ir(f"/auth/realms/projudi/login-actions/otp?volta={quote(campos.get('volta', ''), safe='')}")
            return self._html("<h1>Entrar na sua conta</h1><div class='alert-error'>Nome de usuário ou senha inválidos.</div>")
        if u.path == "/auth/realms/projudi/login-actions/otp":
            codigo, volta = campos.get("otp", ""), campos.get("volta", "")
            agora = time.time() + RELOGIO           # o "tribunal" confere pelo relógio dele (±1 intervalo)
            valido = codigo not in CODIGOS_USADOS and any(_codigo(agora + d) == codigo for d in (-30, 0, 30))
            if valido and OPCOES["recusar_proximo_codigo"]:
                OPCOES["recusar_proximo_codigo"] = False
                valido = False
            if not valido:
                return self._html(_pagina_otp(volta, "Código autenticador inválido."))
            CODIGOS_USADOS.add(codigo)
            return self._ir(volta + ("&" if "?" in volta else "?") + "code=ok")
        self._html("não encontrado", status=404)


def _posts(caminho):
    return sum(1 for r in REGISTRO if r[0] == "POST" and r[1].endswith(caminho))


def _do_zero(nav):
    """Navegador fechado, sem sessão guardada e sem sessão no "tribunal": o próximo uso faz login."""
    SESSOES.clear()
    nav.executar("sair")
    (PERFIS / "projudi.sessao").unlink(missing_ok=True)


def main_teste():
    srv = ThreadingHTTPServer(("127.0.0.1", PORTA), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    db.iniciar()
    sistemas.HOSTS["projudi"] = "127.0.0.1"
    db.cfg_gravar("projudi_url_login", f"{PROJUDI}/projudi/")
    cripto.segredo_gravar("projudi_usuario", USUARIO)
    cripto.segredo_gravar("projudi_senha", SENHA)
    cripto.segredo_gravar("projudi_totp", SEGREDO)
    nav = sistemas.navegador("projudi")

    def ler_mesa():
        """Uma leitura de mentira: só passa com a sessão viva no "tribunal" (como a lista da Mesa)."""
        nav._preparar()
        valor = next((c["value"] for c in nav.ctx.cookies() if c["name"] == "sessao"), "")
        if valor not in SESSOES:
            raise sistemas.ErroSistema("O Projudi não devolveu a Mesa do Advogado (a sessão pode ter expirado). A lista "
                                       "não foi alterada; tente atualizar de novo.")
        return {"ok": True, "sessao": valor}

    nav._ler_mesa = ler_mesa
    sistemas.RELER_APOS_RECONEXAO.add("ler_mesa")
    nav._manter = lambda: (nav._manter_sessao(), dict(nav.estado))[1]
    nav._preparar_automatico = lambda: nav._preparar()          # sem forçar: respeita a suspensão
    try:
        # 1. relógio fora de hora: o código vai pelo relógio do tribunal e é aceito na primeira vez
        r = nav.executar("testar", timeout=300)
        assert r["info"].get("pagina") == "mesa" and r["info"].get("aba_intimacoes"), r
        assert _posts("/otp") == 1, f"o código deveria ter sido aceito de primeira: {REGISTRO}"
        assert abs(nav.estado["desvio_relogio"] - RELOGIO) <= 2, nav.estado
        assert nav.estado["logado"] and nav.estado["sessao_confirmada"], nav.estado
        print("ok    relógio do tribunal 95 s à frente: código ajustado e aceito")

        # 2. sessão guardada: fechar e reabrir o navegador não faz login de novo
        antes = _posts("/authenticate")
        nav.executar("sair")
        assert (PERFIS / "projudi.sessao").is_file(), "a sessão não foi guardada ao fechar o navegador"
        r = nav.executar("testar", timeout=300)
        assert r["info"].get("pagina") == "mesa" and _posts("/authenticate") == antes, REGISTRO[-8:]
        # sem a sessão guardada, o Chromium perde os cookies de sessão ao fechar: aí o login é refeito
        nav.executar("sair")
        (PERFIS / "projudi.sessao").unlink()
        r = nav.executar("testar", timeout=300)
        assert r["info"].get("pagina") == "mesa" and _posts("/authenticate") == antes + 1, REGISTRO[-8:]
        print("ok    sessão continua depois de fechar e reabrir o navegador")

        # 3. sessão que caiu com o navegador parado: a renovação percebe e refaz o login sozinha
        antes = _posts("/authenticate")
        reconexoes = nav.estado["reconexoes"]
        SESSOES.clear()
        estado = nav.executar("manter", timeout=300)
        assert estado["logado"] and _posts("/authenticate") == antes + 1, (estado, REGISTRO[-8:])
        assert estado["reconexoes"] == reconexoes + 1, estado
        # com a sessão viva, a renovação só confere (sem login)
        estado = nav.executar("manter", timeout=120)
        assert estado["logado"] and _posts("/authenticate") == antes + 1, estado
        print("ok    sessão caída com o navegador parado: reconectada sozinha")

        # 4. sessão que cai no meio de uma leitura: refaz o login e repete a leitura uma vez
        antes = _posts("/authenticate")
        SESSOES.clear()
        r = nav.executar("ler_mesa", timeout=300)
        assert r["ok"] and r["sessao"] in SESSOES and _posts("/authenticate") == antes + 1, (r, REGISTRO[-8:])
        print("ok    sessão caída no meio da leitura: login refeito e leitura repetida")

        # 5. código recusado uma vez: vai o código seguinte e o login conclui
        _do_zero(nav)
        antes = _posts("/otp")
        OPCOES["recusar_proximo_codigo"] = True
        r = nav.executar("testar", timeout=300)
        assert r["info"].get("pagina") == "mesa", r
        assert _posts("/otp") == antes + 2, f"deveria ter enviado o código seguinte: {REGISTRO[-10:]}"
        print("ok    código recusado uma vez: o seguinte foi aceito")

        # 6. chave TOTP errada: duas recusas, o login para e não tenta sozinho (nem depois de reiniciar o serviço)
        _do_zero(nav)
        cripto.segredo_gravar("projudi_totp", OUTRO_SEGREDO)
        antes_otp, antes_senha = _posts("/otp"), _posts("/authenticate")
        try:
            nav.executar("testar", timeout=300)
            raise AssertionError("a chave errada deveria ser recusada")
        except sistemas.ErroSistema as e:
            assert "recusou o código" in str(e) and "duas vezes" in str(e), str(e)
        assert _posts("/otp") == antes_otp + 2 and _posts("/authenticate") == antes_senha + 1, REGISTRO[-10:]
        suspensao = sistemas.suspensao("projudi")
        assert suspensao and suspensao["tipo"] == "codigo" and suspensao["ate"] is None, suspensao
        assert sistemas.estado("projudi")["suspenso"]["manual"], sistemas.estado("projudi")
        for _ in range(2):
            try:
                nav.executar("preparar_automatico", timeout=120)
                raise AssertionError("com o login suspenso, não deveria tentar sozinho")
            except sistemas.ErroLogin as e:
                assert "último login foi recusado" in str(e), str(e)
            assert _posts("/authenticate") == antes_senha + 1, "tentou o login suspenso"
            # reinício do serviço: um navegador novo lê a suspensão do banco
            nav.executar("sair")
            sistemas._NAV.pop("projudi")
            nav = sistemas.navegador("projudi")
            nav._preparar_automatico = lambda: nav._preparar()
        cripto.segredo_gravar("projudi_totp", SEGREDO)
        sistemas.credenciais_alteradas("projudi")
        assert sistemas.suspensao("projudi") is None
        r = nav.executar("preparar_automatico", timeout=300)
        assert r.get("pagina") == "mesa" and _posts("/authenticate") == antes_senha + 2, r
        print("ok    código recusado duas vezes: login parado, também depois de reiniciar, até corrigir o cadastro")

        # 7. tribunal em manutenção: não digita a senha, não suspende e avisa que tenta de novo
        _do_zero(nav)
        OPCOES["manutencao"] = True
        antes = _posts("/authenticate")
        try:
            nav.executar("testar", timeout=300)
            raise AssertionError("com o tribunal em manutenção, o login deveria falhar")
        except sistemas.ErroSistema as e:
            assert "manutenção" in str(e) or "fora do ar" in str(e), str(e)
            assert "tenta de novo sozinho" in str(e), str(e)
        assert _posts("/authenticate") == antes, "digitou a senha com o tribunal fora do ar"
        assert sistemas.suspensao("projudi") is None, "manutenção não é recusa"
        OPCOES["manutencao"] = False
        r = nav.executar("testar", timeout=300)
        assert r["info"].get("pagina") == "mesa", r
        print("ok    tribunal em manutenção: sem senha, sem suspensão; volta quando o tribunal volta")

        # 8. página desconhecida repetida: a espera cresce até parar de tentar sozinho
        duracoes = []
        for _ in range(4):
            nav._suspender(sistemas.ErroLoginInconclusivo("O login não chegou à Mesa do Advogado."))
            f = nav.falha_login
            duracoes.append(None if f["ate"] is None else round(f["ate"] - f["desde"]))
        assert duracoes == [600, 1800, 7200, None], duracoes
        nav._liberar_login()
        print("ok    página desconhecida repetida: 10 min, 30 min, 2 h e depois só manualmente")
    finally:
        nav.executar("sair")
        srv.shutdown()
    print("sessão do Projudi: todos os testes passaram")


if __name__ == "__main__":
    main_teste()
