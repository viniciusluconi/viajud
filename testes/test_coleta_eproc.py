"""Coleta do eproc até a leitura pelo app, com o tribunal simulado no Chromium."""
import io
import os
import sys
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, quote, urlsplit

from fastapi.testclient import TestClient
from pypdf import PdfWriter

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
NUMERO = "0001234-56.2024.8.16.0021"
TEOR = "Despacho de teste. Intime-se a parte para apresentar o cálculo atualizado."
H = {"X-VIAJUD": "1"}


def main_teste():
    with TemporaryDirectory() as dados:
        os.environ["VIAJUD_DADOS"] = dados
        from app import cripto, db, main, pipeline, sistemas

        db.iniciar()
        db.cfg_gravar("coleta_modo", "documentos")      # a exportação completa tem o próprio teste (test_exportacao)
        db.cfg_gravar("eproc_url_login", "https://sso.tjpr.jus.br/login-teste")
        cripto.segredo_gravar("eproc_usuario", "usuario-teste")
        cripto.segredo_gravar("eproc_senha", "senha-teste")
        nav = sistemas.navegador("eproc")
        inesperadas = []
        falhar_html = False
        modo_lista = "normal"
        pdf = io.BytesIO()
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        writer.write(pdf)

        def responder(route):
            nonlocal modo_lista
            req = route.request
            url = urlsplit(req.url)
            qs = parse_qs(url.query)
            acao = qs.get("acao", [""])[0]
            doc = qs.get("doc", [""])[0]
            if url.hostname == "sso.tjpr.jus.br" and url.path == "/login-teste":
                corpo = """<form id="kc-form-login" method="post" action="https://eproc1g.tjpr.jus.br/eproc/controlador.php?acao=login_teste">
                    <input name="username"><input type="password" name="password" hidden autocomplete="one-time-code">
                    <input id="password" type="text" hidden oninput="this.form.querySelector('input[type=password]').value=this.value">
                    <input type="submit" value="Entrar"></form>
                    <script>setTimeout(() => document.querySelector('#password').hidden = false, 650)</script>"""
            elif url.hostname != sistemas.HOSTS["eproc"]:
                inesperadas.append(url.hostname)
                return route.abort()
            elif acao == "login_teste":
                assert parse_qs(req.post_data) == {"username": ["usuario-teste"], "password": ["senha-teste"]}
                corpo = """<select id="selInfraUnidades"></select>
                    <a href="?acao=citacao_intimacao_prazo_aberto_listar&amp;vence_hoje=1">Vence hoje</a>
                    <a href="?acao=citacao_intimacao_prazo_aberto_listar&amp;urgente=1">Urgentes</a>
                    <script>setTimeout(() => {
                      const link = document.createElement('a');
                      link.href = '?acao=citacao_intimacao_prazo_aberto_listar';
                      link.textContent = 'Processos com prazo em aberto'; document.body.append(link);
                    }, 600)</script>"""
            elif acao == "citacao_intimacao_prazo_aberto_listar":
                if "vence_hoje" in qs or "urgente" in qs:
                    inesperadas.append("consulta filtrada")
                    return route.fulfill(content_type="text/html", body="<p>Nenhum registro encontrado</p>")
                corpo = f'<table><tr><td><a href="?acao=processo_selecionar">{NUMERO}</a></td></tr></table>'
                if modo_lista == "paginada":
                    corpo += "<p>2 registros</p>"
                    if "pagina" not in qs:
                        corpo += f'<a rel="next" href="?acao={acao}&amp;pagina=2">Próxima</a>'
                elif modo_lista == "incompleta":
                    corpo += "<p>1 a 1 de 7 registros</p>"
                elif modo_lista == "vazia":
                    corpo = "<p>Nenhum registro encontrado</p>"
                elif modo_lista == "expirada":
                    modo_lista = "normal"
                    corpo = "<h1>Erro</h1><p>Link expirado.</p>"
            elif acao == "processo_selecionar":
                docs = ("DESPADEC1", "QUADRO", "PDF", "HTML", "BLOQUEADO", "CICLO")
                links = "".join(f'<a href="?acao=acessar_documento&doc={d}">{d}</a>' for d in docs)
                corpo = (f"<title>{NUMERO}</title><table><tr><th>Evento</th><th>Data</th><th>Descrição</th>"
                         f"<th>Usuário</th><th>Documentos</th></tr><tr><td>5</td><td>12/11/2026</td>"
                         f"<td>Despacho</td><td>Juízo</td><td>{links}</td></tr></table>")
            elif acao == "acessar_documento" and doc == "DESPADEC1":
                corpo = """<form id="frmImprimirDocHtml" action="?acao=minuta_imprimir"></form>
                    Copiar link para documento: DESPADEC1 <div id="divdochtml"></div>
                    <script>$.ajax({url: "controlador.php?acao=acessar_documento_implementacao&amp;doc=integra"});</script>"""
            elif acao == "acessar_documento_implementacao" and doc == "integra":
                if falhar_html:
                    return route.fulfill(status=503)
                corpo = f"<article><p>{TEOR}</p></article>"
            elif acao == "acessar_documento" and doc == "QUADRO":
                corpo = '<iframe src="about:blank"></iframe><object data="?acao=acessar_documento_implementacao&doc=anexo"></object>'
            elif (acao, doc) in (("acessar_documento", "PDF"), ("acessar_documento_implementacao", "anexo")):
                return route.fulfill(content_type="application/octet-stream", body=pdf.getvalue())
            elif acao == "acessar_documento" and doc == "HTML":
                corpo = "<p>Documento HTML direto.</p>"
            elif acao == "acessar_documento" and doc == "BLOQUEADO":
                corpo = """Copiar link para documento: <iframe src="?acao=intimacao_abrir"></iframe>
                    <object data="https://example.invalid/?acao=acessar_documento"></object>"""
            elif acao == "acessar_documento" and doc == "CICLO":
                corpo = '<embed src="?acao=acessar_documento&doc=CICLO">'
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
            pipeline.gravar_lista("eproc", lista["processos"], lista["avisos"], "teste")
            pid = pipeline.listar_fila("eproc")[0]["id"]
            cliente = TestClient(main.app)
            assert cliente.post("/api/setup", json={"nome": "Teste", "login": "teste", "senha": "123456"}, headers=H).is_success
            assert cliente.post("/api/processar", json={"ids": [pid], "modo": "coletar"}, headers=H).json()["enfileirados"]
            pipeline._coletar(pipeline.FILA_COLETA["eproc"].get_nowait())
            detalhe = cliente.get(f"/api/processos/{pid}").json()
            assert detalhe["status"] == "coletado"
            docs = {d["rotulo"]: d["arquivo"] for d in detalhe["coleta"]["documentos"]}
            assert set(docs) == {"DESPADEC1", "QUADRO", "PDF", "HTML"}
            assert len(detalhe["coleta"]["avisos"]) == 2
            base = f"/api/processos/{pid}/documentos/"
            assert cliente.get(base + quote(docs["DESPADEC1"])).text == TEOR
            assert cliente.get(base + quote(docs["PDF"])).content == pdf.getvalue()
            assert cliente.get(base + "outro.txt").status_code == 404
            assert TestClient(main.app).get(base + quote(docs["DESPADEC1"])).status_code == 401
            arquivos = {a["tipo"]: "/api/arquivos/" + a["caminho"] for a in detalhe["arquivos"]}
            md = cliente.get(arquivos["pacote"]).text
            assert TEOR in md and "Documento HTML direto." in md
            assert "evento 5, BLOQUEADO" in md.split("não coletados")[1]
            with zipfile.ZipFile(io.BytesIO(cliente.get(arquivos["documentos"]).content)) as z:
                assert z.read("documentos/" + docs["DESPADEC1"]).decode() == TEOR
                assert z.read("documentos/" + docs["QUADRO"]) == pdf.getvalue()

            falhar_html = True
            try:
                nav.executar("coletar", lista["processos"][0], {"maxDocs": 1})
            except sistemas.ErroSistema as exc:
                assert "503" in str(exc) and "DESPADEC1" in str(exc)
            else:
                raise AssertionError("O visualizador vazio foi aceito como documento.")
            modo_lista = "paginada"
            paginas = nav.executar("listar")["processos"]
            assert len(paginas) == 1 and len(paginas[0]["intimacoes"]) == 2
            modo_lista = "incompleta"
            try:
                nav.executar("listar")
            except sistemas.ErroSistema as exc:
                assert "preservada" in str(exc)
            else:
                raise AssertionError("Uma lista parcial foi aceita como completa.")
            modo_lista = "vazia"
            assert nav.executar("listar")["processos"] == []
            modo_lista = "expirada"
            assert nav.executar("listar")["processos"][0]["numero"] == NUMERO
            try:
                nav.executar("coletar", {**lista["processos"][0], "numero": NUMERO.replace("56", "57")})
            except sistemas.ErroSistema as exc:
                assert "diverge" in str(exc)
            else:
                raise AssertionError("Uma página de outro processo foi aceita.")
            assert not inesperadas, inesperadas
        finally:
            nav.executar("sair")
    print("Coleta do eproc, detalhe e downloads verificados.")


if __name__ == "__main__":
    main_teste()
