"""Painel do Advogado do eproc nas duas listas (pendentes de citação/intimação e prazo em aberto), com a assinatura
estável na ciência, a migração das assinaturas antigas e o seletor de situação na lista do aplicativo.

PLAYWRIGHT_BROWSERS_PATH=/opt/viajud/ms-playwright ../venv/bin/python testes/test_situacoes_eproc.py
"""
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
DADOS = TemporaryDirectory()
os.environ["VIAJUD_DADOS"] = DADOS.name

from fastapi.testclient import TestClient  # noqa: E402
from playwright.sync_api import expect, sync_playwright  # noqa: E402

from app import cripto, db, eproc, main, pipeline, sistemas  # noqa: E402
from test_acoes_fila import pagina  # noqa: E402

H = {"X-VIAJUD": "1"}
ABERTO = "6006123-17.2026.8.16.0021"      # só com prazo em aberto
MISTO = "6006352-74.2026.8.16.0021"       # uma pendente e uma com prazo em aberto
PENDENTE = "6006514-69.2026.8.16.0021"    # só pendente
LEGADO = "6000190-59.2026.8.16.0087"      # gravado por versão anterior, já protocolado
PENDENTES = "citacao_intimacao_pendente_listar"   # nome hipotético: o coletor segue o link da linha do painel
ENVIO = "Expedida/certificada a intimação eletrônica"


def ato(numero, envio, inicio="", final=""):
    return {"numero": numero, "envio": envio, "inicio": inicio, "final": final}


class Painel:
    def __init__(self):
        self.abertos = [ato(ABERTO, "12/11/2026 16:14:15", "17/11/2026 00:00:00", "08/12/2026 23:59:59"),
                        ato(MISTO, "12/11/2026 16:14:15", "17/11/2026 00:00:00", "08/12/2026 23:59:59"),
                        ato(LEGADO, "04/11/2026 11:24:33", "17/11/2026 00:00:00", "08/12/2026 23:59:59")]
        self.pendentes = [ato(MISTO, "20/11/2026 10:00:00"), ato(PENDENTE, "21/11/2026 09:30:00")]
        self.modo = "normal"
        self.inesperadas = []
        self.pedidos = []

    def painel(self):
        linhas = [("Processos com prazo em aberto", "?acao=citacao_intimacao_prazo_aberto_listar&hash=1", len(self.abertos)),
                  ("Processos com prazo em aberto - urgente", "?acao=citacao_intimacao_prazo_aberto_listar&urgente=1", 0),
                  ("Processos pendentes de citação/intimação - Urgentes", f"?acao={PENDENTES}&urgente=1", 0),
                  ("Processos pendentes de citação/intimação", f"?acao={PENDENTES}&hash=2", len(self.pendentes)),
                  ("Processos pendentes de intimação de homologação de acordo", "?acao=citacao_intimacao_acordo_listar", 0),
                  ("Processos pendentes de citação - art 334 CPC", "?acao=citacao_334_listar", 0)]
        if self.modo == "sem_linha":
            linhas = [l for l in linhas if l[0] != "Processos pendentes de citação/intimação"]
        def celula(rotulo, href, n):
            if self.modo == "zero" and rotulo == "Processos pendentes de citação/intimação":
                return "0"                     # quantidade zero sem link
            return f'<a href="{href}">{n}</a>'
        corpo = "".join(f"<tr><td>{r}</td><td>{celula(r, h, n)}</td></tr>" for r, h, n in linhas)
        return ('<select id="selInfraUnidades"></select><a href="?acao=painel_adv_listar&hash=0">Painel do Advogado</a>'
                '<h1>Painel do Advogado</h1><div>Citações/Intimações</div>'
                f'<table><tr><th>Tipo</th><th>Quantidade</th></tr>{corpo}</table>')

    @staticmethod
    def tabela(atos, colunas):
        cab = "".join(f"<th>{c}</th>" for c in ["Processo", "Classe", "Assunto", "Evento", "Data de Envio", *colunas])
        linhas = []
        for a in atos:
            extra = ([a["inicio"], a["final"]] if colunas[0].startswith("Início") else ["15 dias", "01/12/2026"])
            celulas = "".join(f"<td>{v}</td>" for v in ["EXECUÇÃO DE TÍTULO EXTRAJUDICIAL", "Nota promissória", ENVIO,
                                                         a["envio"], *extra])
            linhas.append(f'<tr><td><a href="?acao=processo_selecionar&num={a["numero"]}">{a["numero"]}</a> '
                          f'Juízo: CAS17VJ01 </td>{celulas}</tr>')
        return f'<table class="infraTable"><tr>{cab}</tr>{"".join(linhas)}</table><p>{len(atos)} registros</p>'

    def responder(self, route):
        req = route.request
        url = urlsplit(req.url)
        qs = parse_qs(url.query)
        acao = qs.get("acao", [""])[0]
        self.pedidos.append((self.modo, acao))
        menu = '<select id="selInfraUnidades"></select><a href="?acao=painel_adv_listar&hash=0">Painel do Advogado</a>'
        if url.hostname == "sso.tjpr.jus.br" and url.path == "/login-teste":
            corpo = """<form id="kc-form-login" method="post" action="https://eproc1g.tjpr.jus.br/eproc/controlador.php?acao=login_teste">
                <input name="username"><input type="password" name="password" hidden autocomplete="one-time-code">
                <input id="password" type="text" oninput="this.form.querySelector('input[type=password]').value=this.value">
                <input type="submit" value="Entrar"></form>"""
        elif url.hostname != sistemas.HOSTS["eproc"]:
            self.inesperadas.append(url.hostname)
            return route.abort()
        elif acao == "login_teste":
            corpo = menu + "<h1>Bem-vindo</h1>"   # sem o quadro: o coletor abre o painel atual
        elif acao == "painel_adv_listar":
            corpo = self.painel()
        elif acao == "citacao_intimacao_prazo_aberto_listar" and "urgente" not in qs:
            corpo = menu + self.tabela(self.abertos, ["Início do Prazo", "Final do Prazo"])
        elif acao == PENDENTES and "urgente" not in qs:
            if self.modo == "erro":
                corpo = "<h1>Erro</h1><p>Link expirado.</p>"
            else:
                corpo = menu + self.tabela(self.pendentes, ["Prazo", "Data limite para ciência"])
        else:
            self.inesperadas.append(acao)
            return route.fulfill(status=404)
        route.fulfill(content_type="text/html; charset=utf-8", body=corpo, headers={"Cache-Control": "no-store"})


def conferir_assinatura():
    pendente = {"juizo": "CAS17VJ01", "classe": "Execução", "assunto": "Nota", "evento": ENVIO,
                "data_envio": "20/11/2026 10:00:00", "inicio_prazo": "", "final_prazo": "", "situacao": "ciencia",
                "prazo": "15 dias", "ultimo_dia_ciencia": "01/12/2026"}
    aberta = {**{k: v for k, v in pendente.items() if k not in ("prazo", "ultimo_dia_ciencia")},
              "situacao": "cumprimento", "inicio_prazo": "02/12/2026 00:00:00", "final_prazo": "22/12/2026 23:59:59"}
    legado = {k: v for k, v in aberta.items() if k != "situacao"}
    assert pipeline.assinatura([pendente], "eproc") == pipeline.assinatura([aberta], "eproc") == pipeline.assinatura([legado], "eproc")
    assert pipeline.assinatura([pendente], "eproc") != pipeline.assinatura([{**pendente, "data_envio": "21/11/2026"}], "eproc")
    # Projudi: inalterado (sem `situacao`, as datas continuam na assinatura).
    assert pipeline.assinatura([legado]) != pipeline.assinatura([{**legado, "final_prazo": "23/12/2026"}])


def main_teste():
    db.iniciar()
    conferir_assinatura()
    db.cfg_gravar("eproc_url_login", "https://sso.tjpr.jus.br/login-teste")
    cripto.segredo_gravar("eproc_usuario", "usuario-teste")
    cripto.segredo_gravar("eproc_senha", "senha-teste")
    admin = TestClient(main.app)
    admin.post("/api/setup", json={"nome": "Adm", "login": "adm", "senha": "testes"}, headers=H).raise_for_status()
    eu = db.um("SELECT * FROM usuarios")

    # Versão anterior: intimação do prazo em aberto sem `situacao`, peça gerada e protocolo registrado com a assinatura
    # antiga (que contava as datas do prazo). A migração recalcula as três e a releitura não muda nada.
    legado = {"juizo": "CAS17VJ01", "classe": "EXECUÇÃO DE TÍTULO EXTRAJUDICIAL", "assunto": "Nota promissória",
              "evento": ENVIO, "data_envio": "04/11/2026 11:24:33", "inicio_prazo": "17/11/2026 00:00:00",
              "final_prazo": "08/12/2026 23:59:59"}
    antiga = pipeline.assinatura([legado])
    lid = db.executar("INSERT INTO processos(sistema, numero, dados, assinatura, assinatura_gerada, presente, status) "
                      "VALUES('eproc', ?, ?, ?, ?, 1, 'concluido')",
                      (LEGADO, db.json_texto({"url": "", "intimacoes": [legado]}), antiga, antiga))[0]
    db.executar("INSERT INTO protocolos_eproc(processo_id, assinatura, versao, usuario_id, evento, prazos, documentos, pasta, "
                "estado, recibo, mensagem, atualizado_em) VALUES(?,?,1,?,'PETIÇÃO','[]','[]','',"
                "'cumprido','Evento 9','Protocolo registrado.',?)", (lid, antiga, eu["id"], db.agora()))
    nova = pipeline.assinatura([legado], "eproc")
    assert nova != antiga
    pipeline.migrar_assinaturas_eproc()
    pipeline.migrar_assinaturas_eproc()          # idempotente
    r = pipeline.carregar(lid)
    assert (r["assinatura"], r["assinatura_gerada"]) == (nova, nova), dict(r)
    assert db.um("SELECT assinatura FROM protocolos_eproc WHERE processo_id=?", (lid,))["assinatura"] == nova

    painel = Painel()
    nav = sistemas.navegador("eproc")

    def simular():
        nav._abrir()
        nav.ctx.route("**/*", painel.responder)

    nav._simular = simular
    nav.executar("simular")

    def atualizar(esperar_completa=True):
        r = nav.executar("listar", pipeline.opcoes_lista("eproc"))
        if esperar_completa:
            assert not r["incompleta"] and not r["avisos"], r
        pipeline.gravar_lista("eproc", r["processos"], r["avisos"], "ok", marcar_ausentes=not r["incompleta"],
                              nao_lidas=r["nao_lidas"])
        return r, {p["numero"]: p for p in admin.get("/api/fila?sistema=eproc").json()["itens"]}

    try:
        # Sem a opção, só o prazo em aberto (protocolo e versões anteriores).
        so_abertos = nav.executar("listar")["processos"]
        assert sorted(p["numero"] for p in so_abertos) == sorted([ABERTO, MISTO, LEGADO])
        assert all("situacao" not in i for p in so_abertos for i in p["intimacoes"])

        r, itens = atualizar()
        assert sorted(itens) == sorted([ABERTO, MISTO, PENDENTE])      # LEGADO já protocolado: fora da lista
        assert [i["situacao"] for i in itens[ABERTO]["intimacoes"]] == ["cumprimento"]
        assert sorted(i["situacao"] for i in itens[MISTO]["intimacoes"]) == ["ciencia", "cumprimento"]
        pend = itens[PENDENTE]["intimacoes"][0]
        assert pend["situacao"] == "ciencia" and pend["prazo"] == "15 dias" and pend["ultimo_dia_ciencia"] == "01/12/2026", pend
        assert not pend["inicio_prazo"] and not pend["final_prazo"]
        # Processo protocolado na versão anterior: mesma assinatura e o protocolo continua reconhecido (por isso ele
        # sai da lista; o protocolo fica na página do processo).
        legado_atual = admin.get(f"/api/processos/{lid}").json()
        assert pipeline.carregar(lid)["assinatura"] == nova and legado_atual["protocolo"] == "Evento 9", legado_atual
        assert not legado_atual["nova_intimacao"] and legado_atual["presente"]

        # Protocolo no eproc com intimação pendente: aceito, com a abertura do prazo antes de peticionar.
        pid = itens[PENDENTE]["id"]
        db.executar("UPDATE processos SET status='concluido', assinatura_gerada=assinatura WHERE id=?", (pid,))
        item = eproc.previa([pid], dict(eu))["itens"][0]
        assert "pendente" not in (item.get("motivo") or ""), item

        # A ciência leva a pendente para o prazo em aberto: a assinatura (e a peça) continua a mesma.
        antes = pipeline.carregar(pid)["assinatura"]
        painel.pendentes = [p for p in painel.pendentes if p["numero"] != PENDENTE]
        painel.abertos.append(ato(PENDENTE, "21/11/2026 09:30:00", "02/12/2026 00:00:00", "22/12/2026 23:59:59"))
        r, itens = atualizar()
        assert pipeline.carregar(pid)["assinatura"] == antes and not itens[PENDENTE]["nova_intimacao"]
        aberta = itens[PENDENTE]["intimacoes"][0]
        assert aberta["situacao"] == "cumprimento" and aberta["final_prazo"] == "22/12/2026 23:59:59"
        assert "prazo" not in aberta and "ultimo_dia_ciencia" not in aberta, aberta

        # Falhas da lista de pendentes não derrubam a de prazo em aberto: a leitura fica incompleta, com aviso.
        misto = db.um("SELECT id, assinatura FROM processos WHERE numero=?", (MISTO,))
        for modo in ("erro", "sem_linha"):
            painel.modo = modo
            r, itens = atualizar(esperar_completa=False)
            assert r["incompleta"] and r["nao_lidas"] == ["ciencia"] and len(r["avisos"]) == 1, painel.pedidos[-8:]
            assert "pendentes" in r["avisos"][0], r
            # A intimação pendente guardada continua: a assinatura (e a peça) não muda.
            assert len(itens[MISTO]["intimacoes"]) == 2, itens[MISTO]["intimacoes"]
            assert pipeline.carregar(misto["id"])["assinatura"] == misto["assinatura"]
        painel.modo = "zero"
        painel.pendentes = []
        r, itens = atualizar()
        assert all(i["situacao"] == "cumprimento" for p in r["processos"] for i in p["intimacoes"])
        painel.modo = "normal"
        painel.pendentes = [ato(MISTO, "20/11/2026 10:00:00")]
        atualizar()
        assert not painel.inesperadas, painel.inesperadas
    finally:
        nav.executar("sair")

    # Tela: o mesmo seletor do Projudi, com os nomes do Painel do Advogado do eproc.
    erros = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pag = pagina(browser, admin, erros, aguardar_fila=False)
        pag.goto("https://aplicativo.test/#intimacoes/eproc")
        situacao = pag.locator("#situacao-lista")
        expect(situacao).to_be_visible()
        expect(situacao.get_by_label("Pendentes de citação/intimação")).to_be_checked()
        expect(situacao.locator('[data-qtd-situacao="ciencia"]')).to_have_text("1")
        expect(situacao.locator('[data-qtd-situacao="cumprimento"]')).to_have_text("3")    # sem o LEGADO, já protocolado
        expect(pag.locator("#tbody tr[data-id]")).to_have_count(1)
        expect(pag.locator("#thead")).to_contain_text("Ciência até")
        linha = pag.locator("#tbody tr[data-id]").first
        expect(linha.locator("a.numero-processo")).to_have_text(MISTO)
        expect(linha.locator(".prazo-col")).to_have_text("15 dias")
        if os.environ.get("VIAJUD_CAPTURA"):
            pag.set_viewport_size({"width": 1366, "height": 560})
            pag.screenshot(path=os.environ["VIAJUD_CAPTURA"].replace(".png", "-pendentes.png"))
        situacao.get_by_label("Com prazo em aberto").check()
        expect(pag.locator("#tbody tr[data-id]")).to_have_count(3)
        expect(pag.locator("#tbody").get_by_text(LEGADO)).to_have_count(0)
        expect(pag.locator("#thead")).not_to_contain_text("Ciência até")
        if os.environ.get("VIAJUD_CAPTURA"):
            pag.screenshot(path=os.environ["VIAJUD_CAPTURA"].replace(".png", "-prazo-aberto.png"))
        mid = db.um("SELECT id FROM processos WHERE numero=?", (MISTO,))["id"]
        pag.goto(f"https://aplicativo.test/#processo/{mid}/intimacoes")
        expect(pag.locator(".intim").first).to_be_visible()
        texto = pag.locator("#proc-conteudo").inner_text()
        assert "Pendente de citação/intimação" in texto and "Com prazo em aberto" in texto, texto
        # Projudi: os nomes da Mesa do Advogado.
        pag.goto("https://aplicativo.test/#intimacoes/projudi")
        expect(pag.locator("#situacao-lista").get_by_label("Aguardando cumprimento")).to_be_checked()
        browser.close()
    assert not erros, erros
    print("eproc: pendentes de citação/intimação e prazo em aberto, assinatura estável, migração e seletor verificados.")


if __name__ == "__main__":
    main_teste()
