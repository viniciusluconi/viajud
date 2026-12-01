"""Sistema judicial FALSO, só para testar o login automático (senha + TOTP) do navegador do servidor.

Imita o essencial do eproc: tela de login, tela de código 2FA e um painel logado com #selInfraUnidades.
Uso: python3 testes/servidor_falso.py PORTA SEGREDO_TOTP
"""
import base64
import hashlib
import hmac
import struct
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs


def codigo(segredo, instante):
    """Implementação independente do TOTP (RFC 6238), para conferir o servidor."""
    chave = base64.b32decode(segredo + "=" * (-len(segredo) % 8))
    h = hmac.new(chave, struct.pack(">Q", int(instante // 30)), hashlib.sha1).digest()
    o = h[-1] & 15
    return "%06d" % ((int.from_bytes(h[o:o + 4], "big") & 0x7FFFFFFF) % 1000000)

USUARIO, SENHA = "12345678900", "senha-teste"
SEGREDO = sys.argv[2] if len(sys.argv) > 2 else "JBSWY3DPEHPK3PXP"
REGISTRO = []


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _cookie(self):
        c = self.headers.get("Cookie", "")
        return dict(x.strip().split("=", 1) for x in c.split(";") if "=" in x)

    def _html(self, corpo, codigo=200, cookie=None):
        dados = f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>eproc falso</title></head><body>{corpo}</body></html>".encode()
        self.send_response(codigo)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        if cookie:
            self.send_header("Set-Cookie", cookie + "; Path=/")
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def _ir(self, destino, cookie=None):
        self.send_response(303)
        self.send_header("Location", destino)
        if cookie:
            self.send_header("Set-Cookie", cookie + "; Path=/")
        self.end_headers()

    def do_GET(self):
        REGISTRO.append(("GET", self.path))
        estado = self._cookie().get("estado", "")
        if self.path.startswith("/login"):
            if estado == "ok":
                return self._ir("/painel")
            return self._html("""<h1>Acesso</h1><form method="post" action="/login">
                <label>Usuário <input type="text" name="txtUsuario"></label>
                <label>Senha <input type="password" name="pwdSenha"></label>
                <button type="submit">Entrar</button></form><a href="#">Esqueci minha senha</a>""")
        if self.path.startswith("/2fa"):
            if estado != "2fa":
                return self._ir("/login")
            return self._html("""<h2>Autenticação em dois fatores</h2><p>Informe o código de autenticação gerado pelo aplicativo.</p>
                <form method="post" action="/2fa"><input type="text" name="txtCodigo" maxlength="6">
                <label><input type="checkbox" name="lembrar"> Lembrar este dispositivo</label>
                <button type="submit">Validar</button></form>""")
        if self.path.startswith("/painel"):
            if estado != "ok":
                return self._ir("/login")
            return self._html("""<div id="divInfraBarraSistema"><select id="selInfraUnidades"><option>Advogado</option></select></div>
                <a href="/eproc/controlador.php?acao=painel_advogado_listar&hash=1">Painel do Advogado</a><p>Bem-vindo.</p>""")
        self._html("não encontrado", 404)

    def do_POST(self):
        tam = int(self.headers.get("Content-Length", "0"))
        campos = {k: v[0] for k, v in parse_qs(self.rfile.read(tam).decode()).items()}
        REGISTRO.append(("POST", self.path, sorted(campos)))
        if self.path == "/login":
            if campos.get("txtUsuario") == USUARIO and campos.get("pwdSenha") == SENHA:
                return self._ir("/2fa", "estado=2fa")
            return self._html("<p>Usuário ou senha inválidos.</p><a href='/login'>voltar</a>")
        if self.path == "/2fa":
            if any(codigo(SEGREDO, time.time() + d) == campos.get("txtCodigo", "") for d in (-30, 0, 30)):
                return self._ir("/painel", "estado=ok")
            return self._html("<p>Código inválido.</p>")
        self._html("não encontrado", 404)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
