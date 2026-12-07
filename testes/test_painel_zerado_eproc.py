"""Painel do Advogado do eproc com todas as quantidades em 0 (sem link na quantidade).

Lista vazia é resultado válido: o coletor não pode ficar esperando o link de "prazo em aberto" até estourar o tempo.
"""
import os
import time
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
NUMERO = "5001234-56.2026.8.24.0023"
H = {"X-VIAJUD": "1"}
S = "eproc_tjsc"


def main_teste():
    with TemporaryDirectory() as dados:
        os.environ["VIAJUD_DADOS"] = dados
        from app import cripto, db, main, pipeline, sistemas
        from app.config import NOME_SISTEMA

        db.iniciar()
        db.cfg_gravar("coleta_modo", "documentos")
        cliente = TestClient(main.app)
        assert cliente.post("/api/setup", json={"nome": "Teste", "login": "teste", "senha": "123456"}, headers=H).is_success

        # Credenciais pela API: a chave "eproc_tjsc_senha" é do TJSC, não do eproc do TJPR.
        r = cliente.post("/api/config/segredos", headers=H,
                         json={f"{S}_usuario": "usuario-sc", f"{S}_senha": "senha-sc"})
        assert r.is_success, r.text
        assert cripto.segredo_ler(f"{S}_usuario") == "usuario-sc"
        assert not cripto.segredo_definido("eproc_usuario")
        assert db.cfg_ler(f"{S}_renovar_sessao") and not db.cfg_ler("eproc_renovar_sessao")
        # Endereço de login de outro tribunal é recusado para o TJSC.
        assert cliente.post("/api/config/segredos", headers=H,
                            json={f"{S}_url_login": "https://eproc1g.tjpr.jus.br/eproc/"}).status_code == 400
        cfg = cliente.get("/api/config").json()
        assert cfg["sistemas"][S]["configurado"] and f"{S}_url_login" in cfg["config"]

        host = sistemas.HOSTS[S]
        assert host == "eproc1g.tjsc.jus.br"
        nav = sistemas.navegador(S)
        inesperadas = []
        postado = {}

        PAINEL = """<select id="selInfraUnidades"></select>
            <a href="?acao=painel_advogado_listar&hash=1">Painel do Advogado</a>
            <table><tr><th>Tipo</th><th>Quantidade</th></tr>
            <tr><td>Processos com prazo em aberto</td><td>{abertos}</td></tr>
            <tr><td>Processos pendentes de citação/intimação</td><td>0</td></tr></table>"""

        com_link = [False]

        def responder(route):
            req = route.request
            url = urlsplit(req.url)
            acao = parse_qs(url.query).get("acao", [""])[0]
            if url.hostname != host:
                inesperadas.append(url.hostname)
                return route.abort()
            if url.path == "/eproc/" and not acao:
                corpo = """<form method="post" action="controlador.php?acao=login_teste">
                    <input name="txtUsuario" id="txtUsuario"><input type="password" name="pwdSenha" id="pwdSenha">
                    <input type="submit" value="Entrar"></form>"""
            elif acao in ("login_teste", "painel_advogado_listar"):
                link = '<a href="?acao=citacao_intimacao_prazo_aberto_listar&hash=2">0</a>'
                corpo = PAINEL.replace("{abertos}", link if com_link[0] else "0")
            elif acao == "citacao_intimacao_prazo_aberto_listar" and com_link[0]:
                # Lista vazia do TJPR: sem texto, só a área da tabela em branco e o contador oculto em 0.
                corpo = """<h1>Processos com prazo em aberto</h1><form><div id="divInfraAreaTabela" class="infraAreaTabela">
                    </div><input type="hidden" id="hdnInfraNroItens" value="0"></form>"""
            else:
                inesperadas.append(acao)
                return route.fulfill(status=404)
            route.fulfill(content_type="text/html; charset=utf-8", body=corpo)

        def simular():
            nav._abrir()
            nav.ctx.route("**/*", responder)

        nav._simular = simular
        try:
            nav.executar("simular")
            t0 = time.monotonic()
            lista = nav.executar("listar")
            assert lista["processos"] == [], lista
            assert not lista.get("incompleta"), lista
            assert time.monotonic() - t0 < 30, "o coletor esperou o link até estourar o tempo"
            # Quantidade 0 com link: a lista abre vazia (como no TJPR) e também precisa ser aceita.
            com_link[0] = True
            t0 = time.monotonic()
            lista = nav.executar("listar")
            assert lista["processos"] == [] and not lista.get("incompleta"), lista
            assert time.monotonic() - t0 < 30, "o coletor não reconheceu a lista vazia do eproc"
            assert not inesperadas, inesperadas
        finally:
            nav.executar("sair")
    print("eproc: painel zerado lido como lista vazia, sem esperar o tempo-limite.")


if __name__ == "__main__":
    main_teste()
