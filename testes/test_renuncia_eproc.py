"""Renúncia ao prazo no eproc (evento "Renúncia ao Prazo", sem documentos), com aplicativo e eproc simulados."""
import json
import os
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
TEMP = TemporaryDirectory()
os.environ["VIAJUD_DADOS"] = TEMP.name
from app import cripto, db, eproc, main, pipeline, sistemas
from app.config import SAIDA, SISTEMAS, TRABALHO

H = {"X-VIAJUD": "1"}
PROXY = {"server": "http://127.0.0.1:9"}
ORIGEM = "https://eproc1g.tjpr.jus.br"
DIA = "12/11/2026 16:14:15"
# Formulário Movimentar/Peticionar: o evento de renúncia proíbe documentos e lista o prazo do evento 6.
FORM = """
<form id="frmProcessoLista" action="?acao=protocolar&caso=CASO" method="post">
<table id="tbInfoProcesso"><tr><td>Número do processo</td><td>NUMERO</td></tr></table>
<input type="hidden" id="hdnTxtNumProcesso" value="NUMERO"><input type="hidden" id="hdnEvento">
<input type="hidden" id="hdnEventoPrazoObrigatorio" value="N"><input type="hidden" id="hdnDocumentoProibido" value="N">
<input type="hidden" id="hdnNumDocumentos" value="0"><input type="hidden" id="prazoFinal" name="prazos">
<input type="hidden" id="documentosFinais" name="documentos">
<input id="txtEvento" name="evento"><button type="button" id="lblListarEvento">Listar Todos</button><div id="divInfraAjaxtxtEvento"></div>
<div id="divExibeLoading" hidden></div><div id="prazos"></div>
<table id="tbDocumentosCadastradas"><tr><th>Seq</th></tr>PENDENTES</table><button type="submit">Peticionar</button></form>
<script>
const el=id=>document.getElementById(id);
el('lblListarEvento').onclick=()=>{
  const div=el('divInfraAjaxtxtEvento'); div.replaceChildren(); div.hidden=false;
  for(const op of EVENTOS){
    const b=document.createElement('button');b.type='button';b.textContent=op;
    b.onclick=async()=>{
      el('txtEvento').value=op;div.hidden=true;el('hdnEvento').value='77';
      el('hdnDocumentoProibido').value=/RENÚNCIA/.test(op)?'S':'N';
      await fetch('?acao_ajax=preparar_movimentacao&caso=CASO',{method:'POST'});
      el('prazos').innerHTML=PRAZO;
    };
    div.append(b);
  }
};
el('frmProcessoLista').onsubmit=()=>{
  if(!confirm('Confirma a movimentação do processo NUMERO?')) return false;
  el('documentosFinais').value=[...document.querySelectorAll('[name=hdnDoc]')].map(e=>e.value).join(',');
  el('prazoFinal').value=[...document.querySelectorAll('[name="selPrazo[]"]:checked')].map(c=>c.value).join(',');
};
</script>
"""
PRAZO = '<label><input type="checkbox" name="selPrazo[]" value="6">Intimação (DIA) - Ref. Evento 6 - Parte</label>'
EVENTOS = ["PETIÇÃO", "CIÊNCIA, COM RENÚNCIA AO PRAZO", "RENÚNCIA AO PRAZO"]
URL_PENDENTES = f"{ORIGEM}/eproc/controlador.php?acao=citacao_intimacao_pendente_listar&hash=abc"
PAGINA_PENDENTES = """<h1>Processos pendentes de citação/intimação</h1>
<form id="frmCompetenciaLista" method="post" action="?acao=citacao_intimacao_pendente_listar&hash=abc">
<input type="hidden" id="hdnInfraItensSelecionados" name="hdnInfraItensSelecionados" value="">BOTAO
<table class="infraTable"><tr><th><input type="checkbox" id="chkTudo"></th><th>Processo</th><th>Evento</th>
<th>Data de envio</th><th>Início do prazo</th></tr>LINHAS</table></form>
<script>
const atualizar=()=>{document.getElementById('hdnInfraItensSelecionados').value=[...document.querySelectorAll('.infraCheckbox')]
  .filter(c=>c.checked).map(c=>c.value).join(',');};
document.querySelectorAll('.infraCheckbox').forEach(c=>c.onclick=atualizar);
function acaoAbrirPrazo(){
  const f=document.getElementById('frmCompetenciaLista');f.action='?acao=preparar_processo_citado&hash=abc';f.submit();
}
</script>"""
BOTAO_ABRIR = '<button type="button" id="btnAbrirPrazo" value="Abrir Prazo" onclick="acaoAbrirPrazo();">Abrir Prazo</button>'
SEM_PECA = {"gerar_peca": False, "depende_do_cliente": False, "motivo_sem_peca": "Apenas ciência da decisão."}


def criar_caso(n, status="sem_peca", resultado=SEM_PECA, pendente=False):
    numero = f"{n:07d}-11.2026.8.16.0001"
    prazo = {"evento": "Intimação", "data_envio": DIA, "inicio_prazo": "", "final_prazo": ""}
    if pendente:
        prazo.update(inicio_prazo="Aguarda publicação no DJEN", situacao="ciencia")
    url = f"{ORIGEM}/eproc/controlador.php?acao=processo_selecionar&caso={n}"
    origem = {"numero": numero, "url": url, "intimacoes": [prazo]}
    pasta = TRABALHO / str(n)
    pasta.mkdir()
    situacao = "Status:AGUARD. ABERTURA" if pendente else "Status:ABERTO"
    pac = {"numero": numero, "intimacoes": [prazo], "eventos": [{"seq": 6, "data": DIA, "descricao": f"Intimação {situacao}"}]}
    (pasta / "pacote.json").write_text(json.dumps(pac))
    (pasta / "pacote.md").write_text("autos")
    arquivos = []
    if status == "concluido":
        (SAIDA / str(n)).mkdir()
        (SAIDA / str(n) / "Peça.pdf").write_bytes(b"%PDF-1.4 teste")
        arquivos = [{"nome": "Peça.pdf", "tipo": "peca_pdf", "caminho": f"{n}/Peça.pdf"}]
    ass = pipeline.assinatura([prazo], "eproc")
    pid = db.executar("""INSERT INTO processos(sistema,numero,arquivos,resultado,dados,assinatura,assinatura_gerada,
       pasta,status,versao,presente) VALUES('eproc',?,?,?,?,?,?,?,?,1,1)""",
       (numero, db.json_texto(arquivos), db.json_texto(resultado), db.json_texto(origem), ass, ass, str(pasta), status))[0]
    return {"pid": pid, "origem": origem, "envios": [], "perder": False, "pendente": pendente, "aberto": False,
            "pendentes": ""}


def principal():
    db.iniciar()
    # O painel só lista os tribunais com acesso cadastrado; a tela de teste usa todos eles.
    for sistema in SISTEMAS:
        cripto.segredo_gravar(f"{sistema}_usuario", "teste")
        cripto.segredo_gravar(f"{sistema}_senha", "teste")
    cliente = TestClient(main.app)
    cliente.post("/api/setup", headers=H, json={"nome": "Equipe", "login": "equipe", "senha": "eprocteste"}).raise_for_status()
    casos = {
        "1": criar_caso(1),                                                    # sem peça, prazo aberto (pela tela)
        "2": criar_caso(2, "concluido", {"gerar_peca": True, "depende_do_cliente": True}),   # peça pronta, pendência
        "3": criar_caso(3, pendente=True),                                     # intimação pendente: abre e renuncia
        "4": criar_caso(4, pendente=True),                                     # DJEN: nada é renunciado
        "5": criar_caso(5),                                                    # PDF pendente na seleção
        "6": criar_caso(6),                                                    # resposta perdida: conferir
        "7": criar_caso(7, "nova", {}),                                        # sem análise
        "8": criar_caso(8),                                                    # eproc sem o evento de renúncia
        "9": criar_caso(9, pendente=True),                                     # DJEN e o prazo fora do formulário
    }
    casos["5"]["pendentes"] = '<tr><td><input name="hdnDoc" value="900"></td></tr>'
    lista = {"nao_apto": False, "aberturas": []}
    nav = sistemas.navegador("eproc")

    def tribunal(route):
        req = route.request
        u = urlsplit(req.url)
        assert u.netloc == sistemas.HOSTS["eproc"]
        q = parse_qs(u.query)
        if q.get("acao") == ["citacao_intimacao_pendente_listar"]:
            linhas = "".join(
                f'<tr><td><input class="infraCheckbox" type="checkbox" name="chkInfraItem{n}" value="{n}|x{n}"></td>'
                f'<td><a href="?acao=processo_selecionar&caso={n}">{c["origem"]["numero"]}</a></td><td>Intimação</td>'
                f'<td>{DIA}</td><td>Aguarda publicação no DJEN</td></tr>'
                for n, c in casos.items() if c["pendente"] and not c["aberto"])
            html = PAGINA_PENDENTES.replace("LINHAS", linhas).replace("BOTAO", BOTAO_ABRIR)
            return route.fulfill(content_type="text/html; charset=utf-8", body=html)
        if q.get("acao") == ["preparar_processo_citado"]:
            campos = parse_qs(req.post_data or "")
            marcados = [v.split("|")[0] for v in campos["hdnInfraItensSelecionados"][0].split(",")]
            lista["aberturas"].append(marcados)
            if lista["nao_apto"]:
                return route.fulfill(content_type="text/html; charset=utf-8",
                                     body="<h1>Erro</h1><p>Nenhum prazo apto para abertura nos processos selecionados.</p>")
            for n in marcados:
                casos[n]["aberto"] = True
            return route.fulfill(content_type="text/html; charset=utf-8",
                                 body="<h1>Movimentação Processual em Bloco</h1><p>Movimentação realizada com sucesso.</p>")
        caso_id = q["caso"][0]
        c = casos[caso_id]
        acao = (q.get("acao") or q["acao_ajax"])[0]
        numero = c["origem"]["numero"]
        if acao == "preparar_movimentacao":
            return route.fulfill(body="<resultado/>")
        if acao == "processo_movimento_consultar":
            eventos = ["PETIÇÃO"] if caso_id == "8" else EVENTOS
            prazo = "" if caso_id == "9" else PRAZO.replace("DIA", DIA)      # 9: o prazo não aberto não aparece
            html = (FORM.replace("CASO", caso_id).replace("NUMERO", numero).replace("PENDENTES", c["pendentes"])
                    .replace("PRAZO", json.dumps(prazo)).replace("EVENTOS", json.dumps(eventos)))
        elif acao in ("processo_selecionar", "protocolar"):
            if acao == "protocolar":
                assert req.method == "POST"
                c["envios"].append(parse_qs(req.post_data, keep_blank_values=True))
            evento = ""
            if c["envios"] and not c["perder"]:
                nome = c["envios"][-1]["evento"][0]
                evento = f'<tr id="trEvento9"><td>9</td><td></td><td>{nome} - Refer. ao Evento: 6</td></tr>'
            html = (f'<span id="txtNumProcesso">{numero}</span><table id="tblEventos">{evento}'
                    '<tr id="trEvento6"><td>6</td><td></td><td>Intimação</td></tr></table>'
                    f'<a href="?acao=processo_movimento_consultar&caso={caso_id}">Movimentar/Peticionar</a>')
        else:
            raise AssertionError(acao)
        route.fulfill(content_type="text/html; charset=utf-8", body=html)

    def abrir():
        nav.pw = sync_playwright().start()
        nav.browser_teste = nav.pw.chromium.launch(proxy=PROXY)
        nav.ctx = nav.browser_teste.new_context()
        nav.ctx.route("**/*", tribunal)
        nav.page = nav.ctx.new_page()
    nav._simular = abrir

    def listado(c):
        if not c["pendente"] or not c["aberto"]:
            return c["origem"]
        aberto = {"situacao": "cumprimento", "inicio_prazo": "24/11/2026 00:00:00", "final_prazo": "15/12/2026 23:59:59"}
        return {**c["origem"], "intimacoes": [{**a, **aberto} for a in c["origem"]["intimacoes"]]}
    nav._listar = lambda opcoes=None: {"processos": [listado(c) for c in casos.values()], "pendentes_url": URL_PENDENTES}
    nav.executar("simular")

    def servir(route):
        r = route.request
        u = urlsplit(r.url)
        if u.hostname != "app.test":
            return route.abort()
        h = {k: v for k, v in r.headers.items() if k in ("x-viajud", "content-type")}
        resp = cliente.request(r.method, u.path, params=u.query, headers=h, content=r.post_data_buffer)
        route.fulfill(status=resp.status_code, content_type=resp.headers.get("content-type"), body=resp.content)

    def aguardar(n):
        fim = time.monotonic() + 25
        r = None
        while time.monotonic() < fim:
            r = db.um("SELECT * FROM protocolos_eproc WHERE processo_id=?", (n,))
            if r and r["estado"] not in ("preparando", "enviando"):
                return r
            time.sleep(.03)
        raise AssertionError(r and r["mensagem"])

    def previa(n):
        return cliente.post(f"/api/processos/{n}/eproc/renuncia/previa", headers=H, json={}).json()

    def renunciar(n, **extra):
        p = previa(n)
        corpo = {"versao": p["versao"], "assinatura": p["assinatura"], "confirmar": True, **extra}
        return cliente.post(f"/api/processos/{n}/eproc/renunciar", headers=H, json=corpo)

    def processo(n):
        return cliente.get(f"/api/processos/{n}", headers=H).json()

    try:
        assert TestClient(main.app).post("/api/processos/1/eproc/renuncia/previa", headers=H, json={}).status_code == 401
        # Sem análise concluída: nada a renunciar.
        assert "análise concluída" in previa(7)["motivo"]
        assert not processo(7)["renuncia_eproc"]["pode"]
        assert processo(1)["renuncia_eproc"] == {"pode": True, "motivo": "", "atual": False}
        p1 = previa(1)
        assert p1["prazos"] == [{"seq": 6, "ato": "Intimação", "data": DIA, "fim": "", "pendente": False}], p1
        assert not p1["abrir"] and not p1["conferir_cliente"] and not p1["tem_peca"]
        assert p1["justificativa"] == "Apenas ciência da decisão."
        corpo = {"versao": p1["versao"], "assinatura": p1["assinatura"], "confirmar": True}
        assert cliente.post("/api/processos/1/eproc/renunciar", headers=H, json={**corpo, "versao": 9}).status_code == 409
        assert cliente.post("/api/processos/1/eproc/renunciar", headers=H, json={**corpo, "confirmar": False}).status_code == 409
        assert cliente.post("/api/processos/1/eproc/renunciar", headers=H, json={**corpo, "extra": 1}).status_code == 422
        assert not casos["1"]["envios"]

        # Pela tela: a linha sem peça tem "Renunciar prazo" em destaque, e a confirmação enfileira a renúncia.
        with sync_playwright() as pw:
            browser = pw.chromium.launch(proxy=PROXY)
            pg = browser.new_page()
            pg.route("**/*", servir)
            pg.goto("http://app.test/")
            # O sistema é escolhido na lista do painel, que já vem aberta na página de intimações.
            if pg.locator('[data-p=intimacoes]').get_attribute("aria-expanded") != "true":
                pg.locator('[data-p=intimacoes]').click()
            pg.locator('#submenu-intimacoes [data-sub=eproc]').click()
            pg.locator("#situacao-lista").get_by_label("Com prazo em aberto").check()
            botao = pg.locator('tr[data-id="1"] [data-acao="renunciar"]').first
            expect(botao).to_have_text("Renunciar prazo")
            expect(pg.locator('tr[data-id="7"] [data-acao="renunciar"]')).to_have_count(0)
            botao.click()
            dialogo = pg.get_by_role("dialog", name="Renunciar prazo no eproc")
            expect(dialogo).to_contain_text("Evento 6 · Intimação")
            expect(dialogo).to_contain_text("“Renúncia ao Prazo”, sem documentos")
            dialogo.get_by_role("button", name="Confirmar renúncia do prazo").click()
            expect(dialogo).to_have_count(0)
            r = aguardar(1)
            assert r["estado"] == "cumprido" and r["recibo"] == "Evento 9" and r["renuncia"] == 1, r["mensagem"]
            assert r["evento"] == "RENÚNCIA AO PRAZO" and r["documentos"] == "[]"
            [envio] = casos["1"]["envios"]
            assert envio["evento"] == ["RENÚNCIA AO PRAZO"] and envio["prazos"] == ["6"] and envio["documentos"] == [""]
            d = processo(1)
            assert d["status"] == "sem_peca" and d["protocolo"] == "Evento 9" and d["renuncia_eproc"]["atual"]
            # Renunciado: sai da lista na hora; o histórico mostra a renúncia na página do processo.
            pg.reload()
            pg.locator("#situacao-lista").get_by_label("Com prazo em aberto").check()
            expect(pg.locator('tr[data-id="5"]')).to_be_visible()
            expect(pg.locator('tr[data-id="1"]')).to_have_count(0)
            pg.goto("http://app.test/#processo/1/intimacoes")
            expect(pg.locator("#protocolo-processo")).to_contain_text("Evento 9 no eproc · prazo renunciado")
            expect(pg.locator("#protocolo-processo")).to_contain_text("Prazos renunciados: evento 6")
            # Peça pronta: protocolar em destaque e a renúncia em Mais ações.
            pg.goto("http://app.test/#processo/2")
            expect(pg.locator('#proc-cab [data-acao="protocolar"]')).to_have_text("Protocolar no eproc")
            expect(pg.locator('#pagina-processo [data-acao="renunciar"]')).to_have_count(1)
            browser.close()
        assert cliente.post("/api/processos/1/eproc/renunciar", headers=H, json=corpo).status_code == 409

        # Pendência do cliente: exige a confirmação expressa. Depois da renúncia, a peça não pode mais ser protocolada.
        p2 = previa(2)
        assert p2["conferir_cliente"] and p2["depende_do_cliente"] and p2["tem_peca"]
        assert renunciar(2).status_code == 409 and not casos["2"]["envios"]
        assert renunciar(2, confirmar_pendencia_cliente=True).status_code == 202
        assert aguardar(2)["recibo"] == "Evento 9"
        assert processo(2)["status"] == "concluido"
        motivo = cliente.post("/api/fila/eproc/protocolos/previa", headers=H, json={"ids": [2]}).json()["itens"][0]["motivo"]
        assert "Já existe protocolo" in motivo

        # Intimação pendente: abre o prazo deste processo e depois renuncia.
        p3 = previa(3)
        assert p3["abrir"] and p3["prazos"][0]["pendente"]
        assert renunciar(3).status_code == 202
        r = aguardar(3)
        assert r["estado"] == "cumprido" and r["ciencia"] == 1 and r["recibo"] == "Evento 9", r["mensagem"]
        assert lista["aberturas"] == [["3"]] and casos["3"]["envios"][0]["prazos"] == ["6"]

        # DJEN: o eproc não deixa abrir; a renúncia vai por "Ciência, com Renúncia ao Prazo", com o prazo marcado.
        lista["nao_apto"] = True
        assert renunciar(4).status_code == 202
        r = aguardar(4)
        assert r["estado"] == "cumprido" and not r["ciencia"] and r["recibo"] == "Evento 9", r["mensagem"]
        assert r["evento"] == "CIÊNCIA, COM RENÚNCIA AO PRAZO" and processo(4)["status"] == "sem_peca"
        [envio] = casos["4"]["envios"]
        assert envio["evento"] == ["CIÊNCIA, COM RENÚNCIA AO PRAZO"] and envio["prazos"] == ["6"] and envio["documentos"] == [""]
        # DJEN sem o prazo no formulário: nada é enviado, a página fica no diagnóstico e dá para tentar de novo.
        assert renunciar(9).status_code == 202
        r = aguardar(9)
        assert r["estado"] == "falhou" and not r["ciencia"] and "DJEN" in r["mensagem"], r["mensagem"]
        assert not casos["9"]["envios"] and processo(9)["status"] == "sem_peca" and processo(9)["renuncia_eproc"]["pode"]
        from app.config import DIAGNOSTICO
        assert list(DIAGNOSTICO.glob("eproc_*_renuncia.html"))

        # PDF esquecido na seleção do eproc: seguiria junto com a renúncia; nada é enviado.
        assert renunciar(5).status_code == 202
        r = aguardar(5)
        assert r["estado"] == "falhou" and "PDFs pendentes" in r["mensagem"] and not casos["5"]["envios"], r["mensagem"]

        # O eproc não oferece o evento de renúncia (só "Ciência, com renúncia" não serve): nada é enviado.
        assert renunciar(8).status_code == 202
        r = aguardar(8)
        assert r["estado"] == "falhou" and "evento de renúncia" in r["mensagem"] and not casos["8"]["envios"]

        # Resposta perdida depois do envio: incerto, com a conferência pelo número do evento.
        casos["6"]["perder"] = True
        assert renunciar(6).status_code == 202
        r = aguardar(6)
        assert r["estado"] == "incerto" and r["mensagem"].startswith(eproc.INCERTO_RENUNCIA), r["mensagem"]
        assert processo(6)["tem_protocolo_incerto"] and not processo(6)["renuncia_eproc"]["pode"]
        conferir = f'/api/processos/6/protocolos/{r["id"]}/conferir'
        assert cliente.post(conferir, headers=H, json={"confirmacao": "abc"}).status_code == 400
        assert cliente.post(conferir, headers=H, json={"confirmacao": "Evento 9"}).is_success
        assert processo(6)["protocolo"] == "Evento 9"
        assert not {1, 2, 3, 4, 6} & {i["id"] for i in cliente.get("/api/fila?sistema=eproc", headers=H).json()["itens"]}
        print("OK: renúncia ao prazo no eproc pela tela e pela API, pendência do cliente, abertura, DJEN (ciência com renúncia), PDF pendente, "
              "evento ausente e conferência.")
    finally:
        nav.executar("sair")


if __name__ == "__main__":
    principal()
