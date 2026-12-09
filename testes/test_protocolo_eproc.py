"""Peticionamento via aplicativo e eproc simulados, sem conexão de rede com o tribunal."""
import hashlib
import io
import json
import os
import re
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright
from pypdf import PdfWriter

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
FORM = """
<form id="frmProcessoLista" action="?acao=protocolar&caso=CASO" method="post">
<table id="tbInfoProcesso"><tr><td>Número do processo</td><td>NUMERO</td></tr></table>
<input type="hidden" id="hdnTxtNumProcesso" value="NUMERO"><input type="hidden" id="hdnEvento">
<input type="hidden" id="hdnEventoPrazoObrigatorio" value="N"><input type="hidden" id="hdnDocumentoProibido" value="N">
<input type="hidden" id="hdnNumDocumentos" value="0"><input type="hidden" id="prazoFinal" name="prazos">
<input type="hidden" id="documentosFinais" name="documentos">
<input id="txtEvento" name="evento"><button type="button" id="lblListarEvento">Listar Todos</button><div id="divInfraAjaxtxtEvento"></div>
<div id="divExibeLoading" hidden></div><div id="prazos"></div>
<button type="button" id="lblAdicionarDocumento">Adicionar mais Documentos</button><div id="documentos"></div>
<button type="button" id="btnEnviarArquivos">Confirmar seleção de documentos</button>
<table id="tbDocumentosCadastradas"><tr><th>Seq</th><th>Formato</th><th>Nome Documento</th><th>Tamanho</th><th>Tipo Documento</th>
<th>Sigilo</th></tr></table><button type="submit">Peticionar</button>
<button type="button" onclick="alert('Inesperado')">Assinar com Certificado Digital</button></form>
<script>
const el=id=>document.getElementById(id);
let qtd=0;
function menu(campo,opcoes,selecionar){
  const div=el('divInfraAjax'+campo); div.replaceChildren(); div.hidden=false;
  for(const op of opcoes){
    const b=document.createElement('button');b.type='button';b.textContent=op;
    b.onclick=()=>{el(campo).value=op;div.hidden=true;selecionar(op);};div.append(b);
  }
}
el('lblListarEvento').onclick=()=>menu('txtEvento',['PETIÇÃO','PETIÇÃO - JUNTADA DE DOCUMENTO'],async evento=>{
  el('hdnEvento').value='3';el('divExibeLoading').hidden=false;
  await fetch('?acao_ajax=preparar_movimentacao&caso=CASO',{method:'POST'});
  el('prazos').innerHTML=evento==='PETIÇÃO'?`<fieldset id="fldPrazo">
  <label><input type="checkbox" name="selPrazo[]" value="6" checked>Intimação (DIA) - Ref. Evento 6 - Parte</label>
  <label><input type="checkbox" name="selPrazo[]" value="2" checked>Intimação (01/01/2026 11:10:00) - Ref. Evento 2 - Outra parte</label></fieldset>`:'';
  el('divExibeLoading').hidden=true;
});
function adicionar(){
  const i=++qtd;const g=document.createElement('fieldset');g.id='fldInfDocumento'+i;
  g.innerHTML=`<input type="file"><input type="hidden" id="fleArquivo_${i}"><input id="txtTipo_${i}">
    <button type="button" id="lblListarTipo_${i}">Listar todos</button><div id="divInfraAjaxtxtTipo_${i}"></div>
    <input type="hidden" id="selTipoArquivo_${i}">
    <select id="selIdSigilo_${i}"><option value="0">Sem Sigilo (Nível 0)</option><option value="1">Segredo de Justiça (Nível 1)</option></select>
    <input id="txtObservacao_${i}">`;
  el('documentos').append(g);
  g.querySelector('[type=file]').onchange=e=>el('fleArquivo_'+i).value=e.target.files[0].name;
  el('lblListarTipo_'+i).onclick=()=>menu('txtTipo_'+i,['PETIÇÃO','CÁLCULOS','COMPROVANTES','CONTRATO SOCIAL','OUTROS'],
    op=>el('selTipoArquivo_'+i).value=({'PETIÇÃO':'3','CÁLCULOS':'4','COMPROVANTES':'5','CONTRATO SOCIAL':'6','OUTROS':'11'})[op]);
}
adicionar();el('lblAdicionarDocumento').onclick=adicionar;
function inserir(d) {
  const tr=el('tbDocumentosCadastradas').insertRow();
  tr.id=d.id;
  for(const txt of [1,'PDF','',d.bytes+' bytes',d.tipo,d.sigilo,'','','','']) tr.insertCell().textContent=txt;
  const a=document.createElement('a'); a.href='?acao=acessar_documento&caso=CASO&doc='+d.id;
  a.textContent=d.nome.normalize('NFD').replace(/[\u0300-\u036f]/g,'').replaceAll('_',' ');
  const vinculo=document.createElement('b');vinculo.textContent='associado ao processo '+(d.processo || 'NUMERO');
  tr.cells[2].append(a,vinculo);
  for(const [id,val] of [['hdnDoc',d.id],['hdnTipoArquivo_'+d.id,d.tipo],['hdnSigiloArquivo_'+d.id,d.sigilo],['hdnObsArquivo_'+d.id,d.obs||'']]){
    const h=document.createElement('input'); h.type='hidden';h.id=id;h.value=val;
    if(id==='hdnDoc') h.name=id;
    tr.append(h);
  }
  const remover=document.createElement('a');remover.className='btnExcluirDocumento';remover.textContent='Excluir Documento';
  remover.href='#';remover.onclick=async ev=>{
    ev.preventDefault();
    if(!confirm('Confirma exclusão do Documento "'+a.textContent+'"?')) return;
    const r=await fetch('?acao_ajax=excluir_documento_anexo&caso=CASO',{method:'POST',body:d.id});
    if(r.ok){tr.remove();el('hdnNumDocumentos').value=document.querySelectorAll('[name=hdnDoc]').length;}
  };
  tr.cells[9].append(remover);el('hdnNumDocumentos').value=document.querySelectorAll('[name=hdnDoc]').length;
}
for(const d of PENDENTES) inserir(d);
el('btnEnviarArquivos').onclick=async()=>{
  for(let i=1;i<=qtd;i++){
    const file=el('fldInfDocumento'+i).querySelector('[type=file]').files[0];
    const t=el('selTipoArquivo_'+i).value,s=el('selIdSigilo_'+i).value;
    const o=encodeURIComponent(el('txtObservacao_'+i).value);
    const r=await fetch('?acao=teste_upload&caso=CASO&tipo='+t+'&sigilo='+s+'&obs='+o+'&nome='+encodeURIComponent(file.name),{method:'POST',body:file});
    inserir(await r.json());
  }
};
el('frmProcessoLista').onsubmit=()=>{
  el('documentosFinais').value=[...document.querySelectorAll('[name=hdnDoc]')].map(e=>e.value).join(',');
  el('prazoFinal').value=[...document.querySelectorAll('[name="selPrazo[]"]:checked')].map(c=>c.value).join(',');
};
</script>
"""


def pdf(largura):
    f = io.BytesIO()
    w = PdfWriter()
    w.add_blank_page(width=largura, height=300)
    w.write(f)
    return f.getvalue()


def criar_caso(n, com_calculo=False, juntada=False, pendente=False):
    numero = f"{n:07d}-11.2026.8.16.0001"
    prazo = {"evento": "Intimação", "data_envio": DIA, "inicio_prazo": "", "final_prazo": ""}
    if pendente:
        prazo.update(inicio_prazo="Aguarda publicação no DJEN", situacao="ciencia")
    url = f"{ORIGEM}/eproc/controlador.php?acao=processo_selecionar&caso={n}"
    origem = {"numero": numero, "url": url, "intimacoes": [prazo]}
    pasta = TRABALHO / str(n)
    pasta.mkdir()
    status = "Status:AGUARD. ABERTURA" if pendente else "Status:ABERTO"
    pac = {"numero": numero, "intimacoes": [prazo], "eventos": [{"seq": 6, "data": DIA, "descricao": f"Intimação {status}"}]}
    (pasta / "pacote.json").write_text(json.dumps(pac))
    saida = SAIDA / str(n)
    saida.mkdir()
    arquivos = []
    for i, nome in enumerate(["Peça.pdf", "Cálculo.pdf"] if com_calculo else ["Peça.pdf"]):
        (saida / nome).write_bytes(pdf(100+n+i))
        arquivos.append({"nome": nome, "tipo": ("peca_pdf", "calculo_pdf")[i], "caminho": f"{n}/{nome}"})
    ass = pipeline.assinatura([prazo], "eproc")
    resultado = {"providencia": "Juntada de documentos" if juntada else "Manifestação sobre nomeação",
                 "documentos_anexar": ["Contrato social"] if juntada else []}
    pid = db.executar("""INSERT INTO processos(sistema,numero,arquivos,resultado,dados,assinatura,assinatura_gerada,
       pasta,status,versao) VALUES('eproc',?,?,?,?,?,?,?,'concluido',1)""",
       (numero, db.json_texto(arquivos), db.json_texto(resultado), db.json_texto(origem), ass, ass, str(pasta)))[0]
    return {"pid": pid, "origem": origem, "uploads": [], "envios": [], "perder": False, "estranho": False,
            "pendentes": {}, "pdfs": {}, "publicados": [], "removidos": [], "pendente": pendente, "aberto": False}


URL_PENDENTES = f"{ORIGEM}/eproc/controlador.php?acao=citacao_intimacao_pendente_listar&hash=abc"
ESTRANHO = "0000099-11.2026.8.16.0001"     # outro processo da lista de pendentes, já marcado: não pode ser aberto
# Como a página real do TJPR (23/11/2026): a barra com "Abrir Prazo" aparece no alto e no fim da lista (mesmo id), as
# caixas atualizam #hdnInfraItensSelecionados e o botão envia o formulário para preparar_processo_citado, sem confirmação.
PAGINA_PENDENTES = """<h1>Processos pendentes de citação/intimação</h1>
<form id="frmCompetenciaLista" method="post" action="?acao=citacao_intimacao_pendente_listar&hash=abc">
<input type="hidden" id="hdnInfraItensSelecionados" name="hdnInfraItensSelecionados" value="">BOTAO
<table class="infraTable"><tr><th><input type="checkbox" id="chkTudo" CHECAR_TUDO></th><th>Processo</th><th>Evento</th>
<th>Data de envio</th><th>Início do prazo</th></tr>LINHAS</table>BOTAO</form>
<script>
const atualizar=()=>{document.getElementById('hdnInfraItensSelecionados').value=[...document.querySelectorAll('.infraCheckbox')]
  .filter(c=>c.checked).map(c=>c.value).join(',');};
document.querySelectorAll('.infraCheckbox').forEach(c=>c.onclick=atualizar);
document.getElementById('chkTudo').onclick=e=>{document.querySelectorAll('.infraCheckbox').forEach(c=>{c.checked=e.target.checked;});atualizar();};
atualizar();
function acaoAbrirPrazo(){
  if(document.getElementById('hdnInfraItensSelecionados').value==''){alert('Marque algum processo para realizar esta operação.');return false;}
  const f=document.getElementById('frmCompetenciaLista');f.action='?acao=preparar_processo_citado&hash=abc';f.submit();
}
</script>"""
BOTAO_ABRIR = '<button type="button" id="btnAbrirPrazo" value="Abrir Prazo" onclick="acaoAbrirPrazo();">Abrir Prazo</button>'


def linha_pendente(valor, numero, marcada=False):
    return (f'<tr><td><input class="infraCheckbox" type="checkbox" name="chkInfraItem{valor}" value="{valor}|x{valor}"'
            f'{" checked" if marcada else ""}></td>'
            f'<td><a href="?acao=processo_selecionar&caso={valor}">{numero}</a></td><td>Intimação</td><td>{DIA}</td>'
            '<td>Aguarda publicação no DJEN</td></tr>')


def preparar_pdf(c, id_doc, nome, conteudo, tipo="3", sigilo="0"):
    d = {"id": id_doc, "nome": nome, "tipo": tipo, "sigilo": sigilo, "bytes": len(conteudo)}
    c["pendentes"][id_doc] = d
    c["pdfs"][id_doc] = conteudo
    return d


def principal():
    db.iniciar()
    # O painel só lista os tribunais com acesso cadastrado; a tela de teste usa todos eles.
    for sistema in SISTEMAS:
        cripto.segredo_gravar(f"{sistema}_usuario", "teste")
        cripto.segredo_gravar(f"{sistema}_senha", "teste")
    cliente = TestClient(main.app)
    cliente.post("/api/setup", headers=H, json={"nome": "Equipe", "login": "equipe", "senha": "eprocteste"}).raise_for_status()
    casos = {str(n): criar_caso(n, n in (1,6), n == 2, n >= 10) for n in range(1, 13)}
    lista_pendentes = {"botao": True, "aberturas": [], "nao_apto": False}
    preparar_pdf(casos["6"], "900", "Peça.pdf", pdf(106))
    for n in (7,8,9):
        nome = "Peça.pdf" if n == 9 else "Petição_antiga_v1.pdf"
        antigo = SAIDA / str(n) / "anterior" / nome
        antigo.parent.mkdir()
        antigo.write_bytes(pdf(140))
        arq = {"nome": nome, "tipo":"peca_pdf", "caminho": antigo.relative_to(SAIDA).as_posix()}
        db.executar("INSERT INTO versoes(processo_id,versao,arquivos) VALUES(?,1,?)", (n, db.json_texto([arq])))
        db.executar("UPDATE processos SET versao=2 WHERE id=?", (n,))
        preparar_pdf(casos[str(n)], "901", nome, pdf(141) if n == 8 else pdf(140))
    nav = sistemas.navegador("eproc")

    def tribunal(route):
        req = route.request
        u = urlsplit(req.url)
        assert u.netloc == sistemas.HOSTS["eproc"]
        q = parse_qs(u.query)
        if q.get("acao") == ["citacao_intimacao_pendente_listar"]:
            assert req.method == "GET"
            linhas = [linha_pendente(n, c["origem"]["numero"]) for n, c in casos.items() if c["pendente"] and not c["aberto"]]
            linhas.append(linha_pendente("99", ESTRANHO, marcada=True))
            botao = BOTAO_ABRIR if lista_pendentes["botao"] else ''
            html = PAGINA_PENDENTES.replace("LINHAS", "".join(linhas)).replace("BOTAO", botao).replace("CHECAR_TUDO", "checked")
            return route.fulfill(content_type="text/html; charset=utf-8", body=html)
        if q.get("acao") == ["preparar_processo_citado"]:
            assert req.method == "POST"
            campos = parse_qs(req.post_data or "")
            marcados = [v.split("|")[0] for v in campos["hdnInfraItensSelecionados"][0].split(",")]
            assert sorted(marcados) == sorted(v.split("|")[0] for k, vs in campos.items() if k.startswith("chkInfraItem") for v in vs)
            lista_pendentes["aberturas"].append(marcados)
            if lista_pendentes["nao_apto"]:      # resposta real do TJPR para intimação pelo DJEN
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
        if acao == "teste_upload":
            c["uploads"].append((req.post_data_buffer, q["tipo"][0], q["sigilo"][0]))
            c.setdefault("obs", []).append(q.get("obs", [""])[0])
            d = preparar_pdf(c, str(111 + len(c["uploads"])), q["nome"][0], req.post_data_buffer, q["tipo"][0], q["sigilo"][0])
            d["obs"] = q.get("obs", [""])[0]            # como no eproc: a descrição volta na linha do PDF
            return route.fulfill(json=d)
        if acao == "acessar_documento":
            assert req.method == "GET"
            return route.fulfill(content_type="application/pdf", body=c["pdfs"][q["doc"][0]])
        if acao == "excluir_documento_anexo":
            assert req.method == "POST" and req.post_data == "901" and caso_id in ("7","9")
            c["removidos"].append(c["pendentes"].pop(req.post_data))
            return route.fulfill(body="ok")
        if acao == "processo_movimento_consultar":
            html = FORM.replace("CASO", caso_id).replace("NUMERO", numero).replace("DIA", DIA).replace("PENDENTES", json.dumps(list(c["pendentes"].values())))
            if c.get("sem_prazo"):          # o formulário não lista o prazo ainda não aberto
                html = re.sub(r'<label><input type="checkbox" name="selPrazo\[\]" value="6".*?</label>', '', html)
            if c["estranho"]:
                html = html.replace('<table id="tbDocumentosCadastradas">', '<table id="tbDocumentosCadastradas"><tr><td><input name="hdnDoc" value="999"></td></tr>')
        elif acao in ("processo_selecionar", "protocolar"):
            if acao == "protocolar":
                assert req.method == "POST"
                c["envios"].append(parse_qs(req.post_data, keep_blank_values=True))
                c["publicados"] = c["envios"][-1]["documentos"][0].split(",")
                assert c["publicados"] == list(c["pendentes"])
                c["pendentes"].clear()
                if caso_id == "5":
                    c["pdfs"]["800"] = c["pdfs"][c["publicados"][0]]
                    c["publicados"] = ["800"]
            evento = ""
            if c["envios"] and not c["perder"]:
                docs = "".join(f'<a href="?acao=acessar_documento&caso={caso_id}&doc={id_doc}">DOC</a>' for id_doc in c["publicados"])
                evento = f'<tr id="trEvento9"><td>9</td><td></td><td>PETIÇÃO</td><td></td><td>{docs}</td></tr>'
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
        if not c["pendente"]:
            return c["origem"]
        situacao = {"situacao": "cumprimento", "inicio_prazo": "24/11/2026 00:00:00", "final_prazo": "15/12/2026 23:59:59"} \
            if c["aberto"] else {}
        return {**c["origem"], "intimacoes": [{**a, **situacao} for a in c["origem"]["intimacoes"]]}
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
        while time.monotonic() < fim:
            r = db.um("SELECT * FROM protocolos_eproc WHERE processo_id=?", (n,))
            if r and r["estado"] not in ("preparando", "enviando"):
                return r
            time.sleep(.03)
        raise AssertionError(r and r["mensagem"])

    url_previa = "/api/fila/eproc/protocolos/previa"
    def previa(n):
        return cliente.post(url_previa, headers=H, json={"ids": [n]}).json()["itens"][0]
    def pedido(item):
        return {"confirmar": True, "assinatura": item["assinatura"], "versao": item["versao"], "evento": item["evento"],
                "prazos": [6], "anexos": [], "gerados": [{k: a[k] for k in ("nome", "sha256", "tipo")} | {"sigilo":"Padrão do eproc"} for a in item["gerados"]]}
    def enviar(n, dados):
        return cliente.post(f"/api/processos/{n}/eproc/protocolar", headers=H, files={"pedido": (None, json.dumps(dados))})

    try:
        assert TestClient(main.app).post(url_previa, json={"ids":[1]}, headers=H).status_code == 401
        assert cliente.post(url_previa, json={"ids":[1]}).status_code == 403
        p1 = pedido(previa(1))
        assert enviar(1, {**p1, "versao": 0}).status_code == 409
        assert enviar(1, {**p1, "evento": "RENÚNCIA AO PRAZO"}).status_code == 409
        assert enviar(1, {**p1, "prazos":[5]}).status_code == 409
        assert enviar(1, {**p1, "confirmar":False}).status_code == 409
        errado = {**p1, "gerados": [dict(d, sha256="0"*64) for d in p1["gerados"]]}
        assert enviar(1, errado).status_code == 409
        assert enviar(2, pedido(previa(2))).status_code == 409
        with sync_playwright() as pw:
            browser = pw.chromium.launch(proxy=PROXY)
            pg = browser.new_page()
            pg.route("**/*", servir)
            pg.goto("http://app.test/")
            # O sistema é escolhido na lista do painel, que já vem aberta na página de intimações.
            if pg.locator('[data-p=intimacoes]').get_attribute("aria-expanded") != "true":
                pg.locator('[data-p=intimacoes]').click()
            pg.locator('#submenu-intimacoes [data-sub=eproc]').click()    # TJPR › Eproc (subitem)
            pg.locator("#situacao-lista").get_by_label("Com prazo em aberto").check()
            pg.locator('tr[data-id="5"] .proc-col').click()
            atalho = pg.locator('#proc-cab [data-acao="protocolar"]')
            expect(atalho).to_have_text("Protocolar no eproc")
            expect(pg.locator('#pagina-processo [data-acao="protocolar"]')).to_have_count(1)   # um só caminho para protocolar
            atalho.click()
            individual = pg.get_by_role("dialog", name="Protocolar no eproc")
            expect(individual.get_by_role("button", name="Peticionar no eproc")).to_be_enabled()
            individual.get_by_role("button", name="Fechar", exact=True).click()
            expect(atalho).to_be_focused()
            pg.go_back()
            assert not casos["5"]["envios"] and not casos["5"]["uploads"]
            pg.locator('[data-sel="1"]').check()
            pg.locator('[data-sel="2"]').check()
            pg.locator('[data-lote="protocolar"]').click()
            modal = pg.get_by_role("dialog").last
            blocos = modal.locator(".processo-eproc")
            expect(blocos).to_have_count(2)
            b1, b2 = blocos.all()
            expect(b1.locator('[data-prazo][value="6"]')).to_be_checked()
            expect(b1.locator('[data-resumo]')).to_have_text("2 PDFs para envio · 1 prazo marcado")
            expect(b2.get_by_text("Com este evento, os prazos da peça permanecerão em aberto.")).to_be_visible()
            b2.locator('[data-evento]').select_option(label="PETIÇÃO")
            expect(b2.locator('[data-prazo][value="6"]')).to_be_checked()
            b2.locator('[data-evento]').select_option(label="PETIÇÃO - JUNTADA DE DOCUMENTO")
            expect(b2.get_by_text("Com este evento, os prazos da peça permanecerão em aberto.")).to_be_visible()
            assert not any(c["uploads"] or c["envios"] for c in casos.values())
            b2.locator('[data-adicionar]').set_input_files({"name":"Contrato.pdf","mimeType":"application/pdf","buffer":pdf(222)})
            expect(b2.locator('[data-resumo]')).to_have_text("2 PDFs para envio · nenhum prazo marcado")
            b2.get_by_role("button", name="Remover").click()
            expect(b2.locator('[data-resumo]')).to_have_text("1 PDF para envio · nenhum prazo marcado")
            expect(b2.locator('[data-adicionar]')).to_be_focused()
            b2.locator('[data-adicionar]').set_input_files({"name":"Contrato.pdf","mimeType":"application/pdf","buffer":pdf(222)})
            # Documento do computador: sempre OUTROS, com a descrição digitada (obrigatória).
            expect(b2.locator('[data-tipo-fixo]')).to_have_text("OUTROS")
            expect(b2.locator('[data-obs]').last).to_be_visible()
            b2.locator('[data-obs]').last.fill("Contrato social da empresa")
            b2.locator('[data-sigilo]').last.select_option(label="Segredo de Justiça (Nível 1)")
            b2.locator('[data-conferencia]').select_option("incluidos")
            modal.get_by_role("button",name="Peticionar em 2 processos").click()
            expect(modal).to_have_count(0)
            for n in (1,2):
                r = aguardar(n)
                assert r["estado"] == "cumprido" and r["recibo"] == "Evento 9", (n,r["mensagem"])
                d = cliente.get(f"/api/processos/{n}").json()
                assert d["protocolo"] == "Evento 9" and d["protocolos"][0]["documentos"][0]["nome"] == "Peça.pdf"
            assert casos["1"]["envios"][0]["prazos"] == ["6"]
            assert casos["2"]["envios"][0]["prazos"] == [""]
            assert casos["2"]["envios"][0]["evento"] == ["PETIÇÃO - JUNTADA DE DOCUMENTO"]
            assert casos["1"]["uploads"] == [(pdf(101),"3","0"),(pdf(102),"4","0")]
            assert casos["2"]["uploads"] == [(pdf(102),"3","0"),(pdf(222),"11","1")]
            assert casos["2"]["obs"] == ["", "Contrato social da empresa"]
            assert enviar(1,p1).status_code == 409
            pg.reload()
            pg.locator("#situacao-lista").get_by_label("Com prazo em aberto").check()
            # Petição protocolada: o processo sai da lista (o histórico fica na página do processo).
            expect(pg.locator('[data-f=com_protocolo]')).to_have_count(0)
            expect(pg.locator('tr[data-id="7"]')).to_be_visible()
            expect(pg.locator('tr[data-id="1"]')).to_have_count(0)
            expect(pg.locator('tr[data-id="2"]')).to_have_count(0)
            assert not {1, 2} & {i["id"] for i in cliente.get("/api/fila?sistema=eproc").json()["itens"]}
            antigo = pedido(previa(7))
            assert enviar(7, antigo).status_code == 202 and aguardar(7)["estado"] == "falhou"
            pg.locator('tr[data-id="7"] [data-acao=protocolar]').click()
            dialogo = pg.get_by_role("dialog", name="Protocolar no eproc")
            troca = dialogo.get_by_role("checkbox", name="Substituir o PDF da versão 1", exact=False)
            expect(troca).not_to_be_checked()
            dialogo.get_by_role("button", name="Peticionar no eproc").click()
            assert not casos["7"]["envios"] and not casos["7"]["removidos"] and not casos["7"]["uploads"]
            troca.check()
            dialogo.get_by_role("button", name="Peticionar no eproc").click()
            assert aguardar(7)["recibo"] == "Evento 9"
            assert casos["7"]["publicados"] == ["112"] and [d["id"] for d in casos["7"]["removidos"]] == ["901"]
            # Intimação pendente: o modal avisa que o prazo será aberto antes de peticionar.
            pg.reload()
            pg.locator("#situacao-lista").get_by_label("Pendentes de citação/intimação").check()
            pg.locator('tr[data-id="10"] [data-acao=protocolar]').click()
            dialogo = pg.get_by_role("dialog", name="Protocolar no eproc")
            expect(dialogo.locator("[data-abrir]")).to_contain_text("o sistema abre o prazo no eproc")
            expect(dialogo.locator('[data-prazo][value="6"]')).to_be_checked()
            expect(dialogo.locator(".autorizacao-envio")).to_contain_text("a abertura dos prazos das intimações pendentes")
            dialogo.get_by_role("button", name="Fechar", exact=True).click()
            assert not lista_pendentes["aberturas"] and not casos["10"]["envios"]
            browser.close()
        p3 = pedido(previa(3))
        casos["3"]["perder"] = True
        assert enviar(3,p3).status_code == 202
        r = aguardar(3)
        assert r["estado"] == "incerto" and not r["recibo"]
        assert enviar(3,p3).status_code == 409 and len(casos["3"]["envios"]) == 1
        conferir = f'/api/processos/3/protocolos/{r["id"]}/conferir'
        assert cliente.post(conferir,headers=H,json={"confirmacao":"abc"}).status_code == 400
        assert cliente.post(conferir,headers=H,json={"confirmacao":"Evento 11"}).is_success
        assert cliente.get("/api/processos/3").json()["protocolo"] == "Evento 11"
        casos["4"]["estranho"] = True
        assert enviar(4,pedido(previa(4))).status_code == 202
        assert aguardar(4)["estado"] == "falhou" and not casos["4"]["uploads"] and not casos["4"]["envios"]
        p5 = pedido(previa(5))
        assert cliente.post("/api/processos/5/protocolar", headers=H, json=p5).status_code == 202
        assert aguardar(5)["recibo"] == "Evento 9"
        assert enviar(6,pedido(previa(6))).status_code == 202 and aguardar(6)["recibo"] == "Evento 9"
        assert casos["6"]["uploads"] == [(pdf(107),"4","0")] and casos["6"]["publicados"] == ["900","112"]
        # A consulta do evento (só leitura) abre o processo pelo link guardado, sem reler as listas do tribunal.
        listagens = []
        listar_original = nav._listar
        import inspect
        # Só as leituras pedidas pela consulta (a atualização automática da fila também lê, em paralelo).
        nav._listar = lambda opcoes=None: (listagens.append(1) if any(f.function == "consultar_opcoes" for f in inspect.stack())
                                           else None, listar_original(opcoes))[1]
        for n in (8,9):
            plano = pedido(previa(n))
            url = f"/api/processos/{n}/eproc/opcoes"
            campos = {k:plano[k] for k in ("evento","assinatura","versao")}
            [doc] = cliente.post(url, headers=H, json=campos).json()["pendentes"]
            assert not listagens, "a consulta releu as listas do tribunal"
            if n == 9:
                # Link guardado que não abre mais (sessão nova): relê as listas e consulta pelo link novo.
                dados = json.loads(db.um("SELECT dados FROM processos WHERE id=9")["dados"])
                db.executar("UPDATE processos SET dados=? WHERE id=9",
                            (json.dumps({**dados, "url": dados["url"].replace("caso=9", "caso=8")}),))
                [doc] = cliente.post(url, headers=H, json=campos).json()["pendentes"]
                assert listagens == [1]
                db.executar("UPDATE processos SET dados=? WHERE id=9", (json.dumps(dados),))
                listagens.clear()
            if n == 8:
                assert doc["versao"] is None
                assert enviar(n,{**plano,"substituir":[{**doc,"versao":1}]}).status_code == 409
                doc.update(sha256=hashlib.sha256(pdf(140)).hexdigest(),versao=1)
            else:
                assert doc["versao"] == 1
            assert enviar(n,{**plano,"substituir":[doc]}).status_code == 202
            r = aguardar(n)
            if n == 8:
                assert r["estado"] == "falhou" and not casos["8"]["uploads"] and not casos["8"]["removidos"] and not casos["8"]["envios"]
            else:
                assert r["recibo"] == "Evento 9" and casos["9"]["publicados"] == ["112"] and len(casos["9"]["removidos"]) == 1
        # Intimação pendente: "Abrir Prazo" só deste processo (desmarca as demais) e depois a petição.
        item = previa(10)
        assert item["abrir"] and item["prazos"] == [{"seq": 6, "ato": "Intimação", "data": DIA, "fim": "", "pendente": True}], item
        assert enviar(10, pedido(item)).status_code == 202
        r = aguardar(10)
        assert r["estado"] == "cumprido" and r["recibo"] == "Evento 9" and r["ciencia"] == 1, r["mensagem"]
        assert lista_pendentes["aberturas"] == [["10"]] and not casos["11"]["aberto"]
        assert casos["10"]["envios"][0]["prazos"] == ["6"]
        p10 = pipeline.carregar(casos["10"]["pid"])
        assert [a["situacao"] for a in json.loads(p10["dados"])["intimacoes"]] == ["cumprimento"]
        assert p10["assinatura"] == item["assinatura"]
        # Sem "Abrir Prazo" (ex.: intimação pelo DJEN): nada é aberto nem protocolado, e a página fica no diagnóstico.
        lista_pendentes["botao"] = False
        assert enviar(11, pedido(previa(11))).status_code == 202
        r = aguardar(11)
        assert r["estado"] == "falhou" and "Abrir Prazo" in r["mensagem"] and not r["ciencia"], r["mensagem"]
        assert not casos["11"]["envios"] and not casos["11"]["uploads"] and len(lista_pendentes["aberturas"]) == 1
        from app.config import DIAGNOSTICO
        assert list(DIAGNOSTICO.glob("eproc_*_pendentes.html"))
        # "Nenhum prazo apto para abertura" (DJEN): protocola sem abrir; o prazo fora do formulário fica sem encerrar.
        lista_pendentes.update(botao=True, nao_apto=True)
        casos["12"]["sem_prazo"] = True
        assert enviar(12, pedido(previa(12))).status_code == 202
        r = aguardar(12)
        assert r["estado"] == "cumprido" and r["recibo"] == "Evento 9" and not r["ciencia"], r["mensagem"]
        assert "não permitiu abrir o prazo" in r["mensagem"] and lista_pendentes["aberturas"][-1] == ["12"]
        assert not casos["12"]["aberto"] and casos["12"]["envios"][0]["prazos"] == [""]
        assert json.loads(pipeline.carregar(casos["12"]["pid"])["dados"])["intimacoes"][0]["situacao"] == "ciencia"
        print("OK: protocolo individual e em lote, PDFs pendentes, reutilização, troca autorizada de versão, recibos e conciliação.")
    finally:
        nav.executar("sair")


if __name__ == "__main__":
    principal()
