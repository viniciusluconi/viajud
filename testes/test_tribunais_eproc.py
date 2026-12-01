"""Outro tribunal no eproc (TJSC), com o tribunal simulado no Chromium.

Confere que um eproc além do TJPR funciona de ponta a ponta e fica separado do TJPR:
- as credenciais gravadas pela API ficam no sistema certo ("eproc_tjsc_*", não "eproc_*");
- o login usa o formulário clássico do eproc no próprio endereço do TJSC;
- a lista e a coleta passam pelo coletor com o host do TJSC (nada vai para o endereço do TJPR);
- o pacote da análise sai como "eproc (TJSC)", com as regras do eproc;
- as Configurações enxergam o TJSC como tribunal conectado.
"""
import os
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

        def responder(route):
            req = route.request
            url = urlsplit(req.url)
            acao = parse_qs(url.query).get("acao", [""])[0]
            if url.hostname != host:
                inesperadas.append(url.hostname)                  # nem o TJPR nem qualquer outro endereço
                return route.abort()
            if url.path == "/eproc/" and not acao:
                # Formulário clássico do eproc (usuário e senha no próprio endereço do tribunal).
                corpo = """<form method="post" action="controlador.php?acao=login_teste">
                    <input name="txtUsuario" id="txtUsuario"><input type="password" name="pwdSenha" id="pwdSenha">
                    <input type="submit" value="Entrar"></form>"""
            elif acao == "login_teste":
                postado.update(parse_qs(req.post_data))
                corpo = """<select id="selInfraUnidades"></select>
                    <a href="?acao=citacao_intimacao_prazo_aberto_listar">Processos com prazo em aberto</a>"""
            elif acao == "citacao_intimacao_prazo_aberto_listar":
                corpo = f'<table><tr><td><a href="?acao=processo_selecionar">{NUMERO}</a></td></tr></table>'
            elif acao == "processo_selecionar":
                corpo = (f"<title>{NUMERO}</title><table><tr><th>Evento</th><th>Data</th><th>Descrição</th>"
                         f"<th>Usuário</th><th>Documentos</th></tr><tr><td>7</td><td>20/11/2026</td>"
                         f'<td>Despacho</td><td>Juízo</td><td><a href="?acao=acessar_documento&doc=HTML">DESPADEC1</a>'
                         f"</td></tr></table>")
            elif acao == "acessar_documento":
                corpo = "<p>Despacho do TJSC: intime-se para manifestação.</p>"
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
            lista = nav.executar("listar")
            assert postado.get("txtUsuario") == ["usuario-sc"] and postado.get("pwdSenha") == ["senha-sc"], postado
            assert [p["numero"] for p in lista["processos"]] == [NUMERO]
            assert db.cfg_ler(f"{S}_ultimo_login") and not db.cfg_ler("eproc_ultimo_login")

            pipeline.gravar_lista(S, lista["processos"], lista["avisos"], "teste")
            item = pipeline.listar_fila(S)[0]
            assert item["sistema"] == S and not pipeline.listar_fila("eproc")
            assert cliente.get(f"/api/fila?sistema={S}").json()["itens"][0]["numero"] == NUMERO
            assert cliente.post("/api/processar", json={"ids": [item["id"]], "modo": "coletar"}, headers=H).json()["enfileirados"]
            pipeline._coletar(pipeline.FILA_COLETA[S].get_nowait())
            detalhe = cliente.get(f"/api/processos/{item['id']}").json()
            assert detalhe["status"] == "coletado", detalhe.get("mensagem")
            arquivos = {a["tipo"]: "/api/arquivos/" + a["caminho"] for a in detalhe["arquivos"]}
            md = cliente.get(arquivos["pacote"]).text
            assert f"- Sistema: {NOME_SISTEMA[S]}" in md and "eproc (TJSC)" in md, md[:400]
            assert "Painel do Advogado" in md                     # as regras do eproc, não as do Projudi
            assert "Despacho do TJSC" in md

            assert sistemas.configurado(S) and not sistemas.configurado("eproc")
            assert len(cliente.get(f"/api/fila?sistema={S}").json()["itens"]) == 1
            assert not inesperadas, inesperadas
        finally:
            nav.executar("sair")
    print("eproc do TJSC: credenciais, login, lista, coleta e pacote verificados, separado do TJPR.")


if __name__ == "__main__":
    main_teste()
