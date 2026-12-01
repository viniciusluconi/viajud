"""Volta à Mesa do Advogado pelo menu Início, e não pela URL.

Reproduz o defeito relatado: depois do protocolo, o app voltava à Mesa abrindo
``mesaAdvogado.do`` diretamente. O Projudi trata essa navegação de primeiro
nível como sessão nova e devolve a tela de login, e o protocolo seguinte falhava
com "Logado no Projudi, mas a Mesa do Advogado não abriu".

O Projudi FALSO daqui faz a mesma coisa: só entrega a Mesa quando o pedido vem
de dentro do frameset (como acontece ao clicar em Início); pedido de documento
de primeiro nível recebe a tela de login. Não acessa o tribunal.

Uso: VIAJUD_DADOS=/tmp/viajud_teste_mesa python3 testes/test_mesa_projudi.py
"""
import os
import shutil
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ.setdefault("VIAJUD_DADOS", "/tmp/viajud_teste_mesa")
shutil.rmtree(os.environ["VIAJUD_DADOS"], ignore_errors=True)

from app import db, sistemas  # noqa: E402

REGISTRO = []


def _livre():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


PORTA = _livre()
PROJUDI = f"http://127.0.0.1:{PORTA}"

MENU = """<!doctype html><meta charset="utf-8">
<div>Usuário: TESTE &nbsp; Atribuição: Advogado (PR00000) &nbsp; Data: hoje</div>
<a href="/projudi/usuario/mesaAdvogado.do" target="corpo">Início</a>
<a href="#" onclick="return false">Ações 1º Grau</a>
<a href="#" onclick="return false">Intimações</a>"""

MESA = """<!doctype html><meta charset="utf-8"><h2>Mesa do(a) Advogado(a)</h2>
<form name="mesaAdvogadoForm" action="/projudi/usuario/mesaAdvogado.do"><input name="lidas"></form>
<p>0 registro(s) encontrado(s)</p>"""

PROCESSO = """<!doctype html><meta charset="utf-8"><h2>Processo 0001234-56.2026.8.16.0021</h2>"""

LOGIN = """<!doctype html><meta charset="utf-8"><h2>Acesso ao Sistema</h2>
<form action="/projudi/home.do"><input name="login"><input type="password" name="senha"></form>"""

FRAMESET = """<!doctype html><html><frameset rows="60,*">
<frame name="menu" src="/projudi/menu.jsp"><frame name="corpo" src="/projudi/usuario/mesaAdvogado.do">
</frameset></html>"""


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):  # noqa: N802
        destino = self.headers.get("Sec-Fetch-Dest", "")
        caminho = self.path.split("?")[0]
        REGISTRO.append((caminho, destino))
        if caminho == "/projudi/" or caminho.endswith("/home.do"):
            corpo = FRAMESET if caminho == "/projudi/" else LOGIN
        elif caminho.endswith("/menu.jsp"):
            corpo = MENU
        elif caminho.endswith("/mesaAdvogado.do"):
            # O ponto do teste: de primeiro nível, o Projudi recomeça o login.
            corpo = LOGIN if destino == "document" else MESA
        elif caminho == "/projudi/processo.do":
            corpo = PROCESSO
        else:
            corpo = "<!doctype html><meta charset='utf-8'><p>vazio</p>"
        dados = corpo.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)


def main_teste():
    srv = ThreadingHTTPServer(("127.0.0.1", PORTA), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    db.iniciar()
    db.cfg_gravar("projudi_url_login", f"{PROJUDI}/projudi/")
    sistemas.HOSTS["projudi"] = "127.0.0.1"
    nav = sistemas.navegador("projudi")

    def cenario():
        """Estado logo depois de um protocolo: processo aberto no frame do Projudi."""
        nav._abrir()
        nav.page.goto(f"{PROJUDI}/projudi/", wait_until="load")
        nav.page.frame(name="corpo").goto(f"{PROJUDI}/projudi/processo.do", wait_until="load")
        nav._injetar()
        assert nav._identificar().get("pagina") == "processo", nav._identificar()
        REGISTRO.clear()
        nav._ir_para_mesa()
        nav._injetar()
        return nav._identificar()

    nav._cenario = cenario
    try:
        info = nav.executar("cenario", timeout=180)
        assert info.get("pagina") == "mesa", f"não voltou para a Mesa: {info}"
        assert info.get("logado") is True, f"perdeu a sessão: {info}"

        mesa = [d for c, d in REGISTRO if c.endswith("/mesaAdvogado.do")]
        assert mesa, f"a Mesa nem foi pedida: {REGISTRO}"
        assert "document" not in mesa, (
            "a Mesa foi aberta por navegação de primeiro nível (URL) — é o que derruba a sessão no "
            f"Projudi: {REGISTRO}")
        assert not any(c.endswith("/home.do") for c, _ in REGISTRO), f"caiu no login: {REGISTRO}"

        # de novo, já estando na Mesa: continua na Mesa e sem passar pelo login
        REGISTRO.clear()
        info = nav.executar("cenario", timeout=180)
        assert info.get("pagina") == "mesa", info
        assert not any(c.endswith("/home.do") for c, _ in REGISTRO), f"caiu no login: {REGISTRO}"
    finally:
        nav.executar("sair")
        srv.shutdown()
    print("volta à Mesa pelo menu Início: todos os testes passaram")


if __name__ == "__main__":
    main_teste()
