"""Exportação completa (Projudi › Exportar Processo › Tudo; eproc › Download Completo), com o tribunal simulado.

Cobre a separação do PDF exportado por documento (rodapés, marcadores, escaneados, páginas de erro do tribunal e
recursos compartilhados do eproc), a seleção dos documentos na íntegra, o pacote com catálogo, a lista branca de
downloads, o fluxo dos coletores no Chromium e a coleta pelo pipeline, inclusive os documentos fora da exportação,
o reaproveitamento do arquivo pronto do eproc e o retorno à leitura documento a documento quando a exportação falha.
"""
import io
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, NumberObject

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
H = {"X-VIAJUD": "1"}
NUM_PJ = "0001234-56.2026.8.16.0021"
NUM_EP = "6001234-56.2026.8.16.0021"
URL_PJ = "https://projudi.tjpr.jus.br/projudi/processo.do?_tj=proc"
URL_EP = f"https://eproc1g.tjpr.jus.br/eproc/controlador.php?acao=processo_selecionar&num_processo={NUM_EP.replace('-', '').replace('.', '')}&hash=p"


# ------------------------------------------------------------ PDFs sintéticos
def _texto(linhas, y=800):
    partes = ["BT", "/F1 9 Tf", f"40 {y} Td", "11 TL"]
    for linha in linhas:
        partes.append("(" + linha.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ") Tj T*")
    partes.append("ET")
    return "\n".join(partes).encode("cp1252")


def montar_pdf(paginas, marcadores=(), compartilhar=False):
    """paginas: [(linhas do corpo, linhas do rodapé)]. compartilhar imita o PDF unificado do eproc: todas as páginas
    recebem o mesmo dicionário de recursos, com os XObjects de todas, e cada uma desenha só o seu."""
    w = PdfWriter()
    fonte = w._add_object(DictionaryObject({
        NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"), NameObject("/Encoding"): NameObject("/WinAnsiEncoding")}))
    fontes = DictionaryObject({NameObject("/F1"): fonte})
    xobjs = DictionaryObject()
    comum = DictionaryObject({NameObject("/Font"): fontes, NameObject("/XObject"): xobjs})
    for i, (corpo, rodape) in enumerate(paginas):
        pagina = w.add_blank_page(width=595, height=842)
        conteudo = b""
        if corpo and compartilhar:
            fx = DecodedStreamObject()
            fx.set_data(_texto(corpo))
            fx.update({NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Form"),
                       NameObject("/BBox"): ArrayObject([NumberObject(0), NumberObject(0), NumberObject(595), NumberObject(842)]),
                       NameObject("/Resources"): DictionaryObject({NameObject("/Font"): fontes})})
            xobjs[NameObject(f"/Fx{i}")] = w._add_object(fx)
            conteudo += f"q /Fx{i} Do Q\n".encode()
        elif corpo:
            conteudo += _texto(corpo)
        if rodape:
            conteudo += b"\n" + _texto(rodape, y=60)
        fluxo = DecodedStreamObject()
        fluxo.set_data(conteudo)
        pagina[NameObject("/Contents")] = w._add_object(fluxo)
        pagina[NameObject("/Resources")] = comum if compartilhar else DictionaryObject({NameObject("/Font"): fontes})
    for titulo, numero in marcadores:
        w.add_outline_item(title=titulo, page_number=numero)
    saida = io.BytesIO()
    w.write(saida)
    return saida.getvalue()


def rodape_pj(ref, movimento, arquivo=None, pagina=1):
    linhas = []
    if arquivo:
        linhas += ["Documento assinado digitalmente, conforme MP nº 2.200-2/2001, Lei nº 11.419/2006, resolução do "
                   "Projudi, do TJPR/OE", "Validação deste em https://projudi.tjpr.jus.br/projudi/ - Identificador: PJ1 AB2"]
    linhas.append(f"PROJUDI - Processo: {NUM_PJ} - Ref. mov. {ref}" + (" - Assinado digitalmente por Fulano Juiz" if arquivo else ""))
    linhas.append(f"10/11/2026: {movimento}." + (f" Arq: {arquivo}" if arquivo else ""))
    linhas.append(f"Página {pagina}")
    return linhas


INICIAL = "JUNTADA DE PETIÇÃO DE INICIAL"
PJ_PDF = montar_pdf([
    (["1º Juizado Especial Cível de Cascavel", "PODER JUDICIÁRIO DO ESTADO DO PARANÁ", NUM_PJ], []),
    (["Data: 10/11/2026", f"Movimentação: {INICIAL}", "Por: Advogado"], rodape_pj("1.0", INICIAL, pagina=2)),
    (["EXCELENTÍSSIMO(A) SENHOR(A) DOUTOR(A) JUIZ(ÍZA) DE DIREITO", "Execução da nota promissória de R$ 500,00."],
     rodape_pj("1.1", INICIAL, "Petição Inicial", 3)),
    (["Diante do exposto, requer a citação do Executado para pagar em 3 dias."], rodape_pj("1.1", INICIAL, "Petição Inicial", 4)),
    ([], rodape_pj("1.2", INICIAL, "Procuração", 5)),
    (["NOTA PROMISSÓRIA nº 1 - R$ 500,00 - vencimento em 10/01/2026 - emitente Fulano de Tal."],
     rodape_pj("1.3", INICIAL, "Nota Promissória", 6)),
    (["Data: 11/11/2026", "Movimentação: JUNTADA DE CERTIDÃO"], rodape_pj("2.0", "JUNTADA DE CERTIDÃO", pagina=7)),
    (["CERTIDÃO - Resultado da ordem SISBAJUD: bloqueado o valor de R$ 123,45 na conta do Executado."],
     rodape_pj("2.1", "JUNTADA DE CERTIDÃO", "SISBAJUD", 8)),
    (["Data: 12/11/2026", "Movimentação: OUTRAS DECISÕES"], rodape_pj("3.0", "OUTRAS DECISÕES", pagina=9)),
    (["DECISÃO - Intime-se o Executado sobre o bloqueio SISBAJUD do mov. 2.1, no prazo de 5 dias."],
     rodape_pj("3.1", "OUTRAS DECISÕES", "Decisão", 10)),
    (["PROJUDI Causa: Erro ao adicionar documento Movimentação: 13/11/2026 - EXPEDIÇÃO DE INTIMAÇÃO"],
     [f"PROJUDI - Processo: {NUM_PJ} - Ref. mov. Erro ao adicionar documento", "Página 11"]),
    (["Data: 14/11/2026", "Movimentação: JUNTADA DE ATO ORDINATÓRIO"], rodape_pj("5.0", "JUNTADA DE ATO ORDINATÓRIO", pagina=12)),
    (["ATO ORDINATÓRIO - Intime-se o Exequente para se manifestar sobre o bloqueio."],
     rodape_pj("5.1", "JUNTADA DE ATO ORDINATÓRIO", "Ato Ordinatório", 13)),
], [("1.1 Petição Inicial - 1Inicial.pdf", 2), ("1.2 Procuração - procuracao.pdf", 4), ("1.3 Nota Promissória - np.pdf", 5),
    ("2.1 SISBAJUD - sisbajud.pdf", 7), ("3.1 Decisão - online.pdf", 9), ("5.1 Ato Ordinatório - online.pdf", 12)])
PJ_EVENTOS = [
    {"seq": 5, "data": "14/11/2026 10:00", "descricao": "JUNTADA DE ATO ORDINATÓRIO", "documentos": ["5.1 Ato Ordinatório"]},
    {"seq": 4, "data": "13/11/2026 10:00", "descricao": "JUNTADA DE CERTIDÃO", "documentos": ["4.1 Certidão"]},
    {"seq": 3, "data": "12/11/2026 10:00", "descricao": "OUTRAS DECISÕES", "documentos": ["3.1 Decisão"]},
    {"seq": 2, "data": "11/11/2026 10:00", "descricao": "JUNTADA DE CERTIDÃO", "documentos": ["2.1 SISBAJUD"]},
    {"seq": 1, "data": "10/11/2026 10:00", "descricao": INICIAL,
     "documentos": ["1.1 Petição Inicial", "1.2 Procuração", "1.3 Nota Promissória"]},
]
PJ_CERTIDAO = montar_pdf([(["CERTIDÃO DO OFICIAL - Executado não localizado no endereço informado."],
                           rodape_pj("4.1", "JUNTADA DE CERTIDÃO", "Certidão", 1))])


def rodape_ep(evento, codigo, pagina=1):
    return [f"Processo {NUM_EP}/PR, Evento {evento}, {codigo}, Página {pagina}"]


EP_PDF = montar_pdf([
    (["Tipo documento:", "Evento:", "CAPA PROCESSO", "PROCESSO", f"Nº {NUM_EP}"], []),
    (["Listagem dos Eventos do Processo", "5 12/11/2026 Proferido despacho de mero expediente", "1 23/10/2026 Distribuído"], []),
    (["PÁGINA DE SEPARAÇÃO", "(Gerada automaticamente pelo sistema.)", "Evento 1"], []),
    (["EXCELENTÍSSIMO(A) SENHOR(A) DOUTOR(A) JUIZ(ÍZA) DE DIREITO", "Execução da nota promissória de R$ 494,78."],
     rodape_ep(1, "INIC1")),
    ([], rodape_ep(1, "OUT2")),
    (["PÁGINA DE SEPARAÇÃO", "(Gerada automaticamente pelo sistema.)", "Evento 5"], []),
    (["DESPACHO - Intime-se o Exequente para juntar o contrato social atualizado, sob pena de extinção."],
     rodape_ep(5, "DESPADEC1")),
], [("Evento 1 - Doc. 1 - PETIÇÃO INICIAL", 3), ("Evento 1 - Doc. 2 - OUTROS", 4),
    ("Evento 5 - Doc. 1 - DESPACHO/DECISÃO", 6)], compartilhar=True)
EP_DOC = montar_pdf([(["Teor de documento lido um a um no eproc."], [])])


def indice_pj():
    return [{"id": d.split(" ")[0], "rotulo": d.split(" ", 1)[1], "seq": e["seq"]} for e in PJ_EVENTOS for d in e["documentos"]]


# ------------------------------------------------------------ unidades
def testar_separacao(dados):
    from app import exportacao
    pdf = Path(dados) / "pj.pdf"
    pdf.write_bytes(PJ_PDF)
    pacote, faltantes = exportacao.montar("projudi", {"sistema": "projudi", "numero": NUM_PJ, "eventos": PJ_EVENTOS,
                                                      "indice": indice_pj(), "avisos": []}, [pdf])
    docs = {d["id"]: d for d in pacote["documentos"]}
    assert list(docs) == ["1.1", "1.2", "1.3", "2.1", "3.1", "5.1"], list(docs)
    assert faltantes == ["4.1"] and pacote["exportacao"]["faltantes"] == ["4.1"]
    assert docs["1.1"]["paginas"] == 2 and len(PdfReader(io.BytesIO(docs["1.1"]["pdf"])).pages) == 2
    assert docs["1.2"]["sem_texto"] and not docs["1.1"]["sem_texto"] and not docs["3.1"]["sem_texto"]
    assert docs["1.1"]["ref"] == "mov. 1.1" and docs["1.1"]["rotulo"] == "Petição Inicial" and docs["5.1"]["data"] == "14/11/2026 10:00"
    texto = docs["1.1"]["texto"]
    assert "requer a citação" in texto and "Documento assinado digitalmente" not in texto and "Página 3" not in texto
    assert texto.count("Assinado digitalmente por Fulano Juiz") == 1      # o carimbo fica uma vez, no fim
    assert any("Erro ao adicionar documento" in a for a in pacote["avisos"])

    pdf_ep = Path(dados) / "ep.pdf"
    pdf_ep.write_bytes(EP_PDF)
    indice = [{"id": "5, DESPADEC1", "rotulo": "DESPADEC1", "seq": 5}, {"id": "4, CERT1", "rotulo": "CERT1", "seq": 4},
              {"id": "1, INIC1", "rotulo": "INIC1", "seq": 1}, {"id": "1, OUT2", "rotulo": "OUT2", "seq": 1}]
    pacote, faltantes = exportacao.montar("eproc", {"sistema": "eproc", "eventos": [], "indice": indice, "avisos": []}, [pdf_ep])
    docs = {d["id"]: d for d in pacote["documentos"]}
    assert list(docs) == ["1, INIC1", "1, OUT2", "5, DESPADEC1"] and faltantes == ["4, CERT1"]
    assert docs["1, INIC1"]["tipo"] == "PETIÇÃO INICIAL" and docs["5, DESPADEC1"]["tipo"] == "DESPACHO/DECISÃO"
    assert docs["1, OUT2"]["sem_texto"] and docs["5, DESPADEC1"]["ref"] == "evento 5, DESPADEC1"
    assert "contrato social atualizado" in docs["5, DESPADEC1"]["texto"] and "Página 1" not in docs["5, DESPADEC1"]["texto"]
    for d in docs.values():                  # sem a poda, cada documento levaria os XObjects do arquivo inteiro
        pagina = PdfReader(io.BytesIO(d["pdf"])).pages[0]
        assert len(pagina["/Resources"]["/XObject"]) <= 1, d["id"]

    assert exportacao.sem_texto("\n".join(rodape_pj("1.2", INICIAL, "Procuração")), 1)
    assert not exportacao.sem_texto("DESPACHO - Cite-se o Executado no endereço da inicial, por carta.", 1)
    ok = exportacao.url_permitida
    assert ok("projudi", "https://portal.tjpr.jus.br/projudi-exportacao/api/download?token=abc")
    assert ok("projudi", "https://portal.tjpr.jus.br/projudi-exportacao/api/remove?token=abc", remover=True)
    assert not ok("projudi", "https://portal.tjpr.jus.br/projudi-exportacao/api/remove?token=abc")
    assert not ok("projudi", "http://portal.tjpr.jus.br/projudi-exportacao/api/download?token=abc")
    assert not ok("projudi", "https://portal.tjpr.jus.br.evil.test/projudi-exportacao/api/download?token=abc")
    assert not ok("projudi", "https://portal.tjpr.jus.br/projudi-exportacao/api/download")
    baixar = "https://eproc1g-down.tjpr.jus.br/eproc/controlador.php?acao=download_completo_download_pronto_enviar&file="
    assert ok("eproc", baixar + "/download72h/1/PR-1_PARTE_1.PDF")
    assert not ok("eproc", baixar + "/etc/passwd") and not ok("eproc", baixar + "/download72h/../x")
    assert not ok("eproc", baixar.replace("eproc1g-down", "eproc1g") + "/download72h/1/x.PDF")


def testar_pacote(dados):
    from app import analise, db, exportacao, openai_ia
    db.iniciar()
    db.cfg_gravar("max_docs", "40")
    pdf = Path(dados) / "pj.pdf"
    pdf.write_bytes(PJ_PDF)
    pacote, _ = exportacao.montar("projudi", {"sistema": "projudi", "numero": NUM_PJ, "eventos": PJ_EVENTOS,
                                              "indice": indice_pj(), "avisos": [], "intimacoes": [], "cabecalho": "Capa"}, [pdf])
    pasta = Path(dados) / "trabalho" / "pacote_teste"
    salvo = analise.salvar_pacote(pacote, pasta)
    integra = {d["id"]: d["motivo"] for d in salvo["documentos"] if d["integra"]}
    assert set(integra) == {"5.1", "3.1", "2.1", "1.1", "1.3"}, integra
    assert integra["5.1"] == "a partir do último ato decisório" and integra["3.1"] == "desde o penúltimo ato decisório"
    assert integra["2.1"].startswith("resultado mais recente (SISBAJUD") and integra["1.3"].startswith("título")
    md = (pasta / "pacote.md").read_text(encoding="utf-8")
    assert "exportação completa pelo próprio sistema" in md and "## Demais documentos dos autos" in md
    catalogo = md.split("## Demais documentos dos autos")[1]
    assert "mov. 1.2 · Procuração" in catalogo and "só imagem" in catalogo and "documentos/" in catalogo
    assert "Intime-se o Exequente" in md.split("## Demais documentos")[0] and "Documento assinado digitalmente" not in md
    (pasta / "tarefa.md").write_text("Tarefa de teste.", encoding="utf-8")
    _, texto, pdfs = openai_ia._contexto(pasta, None, None)
    assert not pdfs, pdfs                    # a procuração escaneada está em arquivo: não vai como imagem
    meta = json.loads((pasta / "pacote.json").read_text(encoding="utf-8"))
    for d in meta["documentos"]:
        d["integra"] = d["id"] == "1.2" or d["integra"]
    (pasta / "pacote.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    _, _, pdfs = openai_ia._contexto(pasta, None, None)
    assert [p.name for p in pdfs] == [d["arquivo"] for d in meta["documentos"] if d["id"] == "1.2"]
    curto = exportacao.selecionar([{**d, "texto": ""} for d in salvo["documentos"]], PJ_EVENTOS, max_docs=2)
    assert list(curto) == ["5.1", "3.1"]


# ------------------------------------------------------------ fluxos no Chromium
PAGINA_PJ = """<table>
<tr><td>5</td><td>14/11/2026 10:00</td><td>JUNTADA DE ATO ORDINATÓRIO</td><td>Servidor</td></tr>
<tr><td>4</td><td>13/11/2026 10:00</td><td>JUNTADA DE CERTIDÃO</td><td>Servidor</td></tr>
<tr><td>3</td><td>12/11/2026 10:00</td><td>OUTRAS DECISÕES</td><td>Juiz</td></tr>
<tr><td>2</td><td>11/11/2026 10:00</td><td>JUNTADA DE CERTIDÃO</td><td>Servidor</td></tr>
<tr><td>1</td><td>10/11/2026 10:00</td><td>JUNTADA DE PETIÇÃO DE INICIAL</td><td>Advogado</td></tr></table>
<input type="button" value="Navegar" onclick="document.location.href='/projudi/processo/navegarProcesso.do?_tj=nav'">
<input type="button" id="btnMenuExportar" value="Exportar Processo▼"><div id="menuBtnExportar" style="display:none">
<input type="button" id="exportarProcessoButton" value="Capa" onclick="disableScreen(); document.location.href='/projudi/processo/exportar.do?_tj=capa'">
<input type="button" id="exportarProcessoButton" value="Tudo" onclick="disableScreen(); document.location.href='/projudi/processo/exportar.do?_tj=tudo'"></div>"""
MENU_PJ = "".join(
    f"<div>{e['seq']} - {e['descricao']}</div>" + "".join(
        f"""<div onclick="updateSelecionado(this); parent.conteudo.location='navegarProcesso.do?_tj=doc{d.split(' ')[0].replace('.', '')}'">{d}</div>"""
        for d in e["documentos"]) for e in reversed(PJ_EVENTOS))


def responder_projudi(estado, inesperadas):
    def responder(route):
        req = route.request
        u = urlsplit(req.url)
        q = parse_qs(u.query)
        if u.hostname != "projudi.tjpr.jus.br":
            inesperadas.append(req.url)
            return route.abort()
        tj = q.get("_tj", [""])[0]
        if u.path == "/projudi/usuario/mesaAdvogado.do":
            corpo = "<p>Mesa do Advogado</p>"
        elif u.path == "/projudi/processo.do" and tj == "vencido":      # endereço de outra sessão
            corpo = "<h1>Erro</h1><p>Não foi possível processar a requisição.</p>"
        elif u.path == "/projudi/processo.do":
            corpo = f"<h3>Processo {NUM_PJ}</h3>" + (PAGINA_PJ.split('<input type="button" id="btnMenuExportar"')[0]
                                                    if tj == "semexportar" else PAGINA_PJ)
        elif u.path == "/projudi/processo/navegarProcesso.do" and tj == "nav":
            return route.fulfill(content_type="text/html; charset=utf-8", body=(
                "<!DOCTYPE html><html><head><meta charset='utf-8'></head><frameset cols='30%,70%'>"
                "<frame name='menumov' src='/projudi/processo/navegarProcesso.do?_tj=menu'>"
                "<frame name='conteudo' src='/projudi/processo/resumo.do?_tj=r'></frameset></html>"))
        elif u.path == "/projudi/processo/navegarProcesso.do" and tj == "menu":
            corpo = MENU_PJ
        elif u.path == "/projudi/processo/navegarProcesso.do" and tj == "doc41":
            corpo = '<iframe src="/projudi/arquivo.do?_tj=arq41"></iframe>'
        elif u.path == "/projudi/processo/resumo.do":
            corpo = f"<p>Processo {NUM_PJ} · Execução de Título Extrajudicial</p>"
        elif u.path == "/projudi/arquivo.do" and tj == "arq41":
            return route.fulfill(content_type="application/pdf", body=PJ_CERTIDAO)
        elif u.path == "/projudi/processo/exportar.do" and tj == "tudo":
            estado["pedidos"] += 1
            corpo = "<p>Exportação solicitada.</p>"
        elif u.path == "/projudi/ajaxUtils.do" and q.get("actionType") == ["ajaxGetTarefasAssincronas"]:
            assert req.method == "POST"
            portal = "https://portal.tjpr.jus.br/projudi-exportacao/api/"
            tarefas = [{"asyc": True, "fileName": "0009999-00_1.pdf", "id": "10", "status": "1",
                        "url": portal + "download?token=outro", "urlRemove": portal + "remove?token=outro"}]
            if estado["pedidos"]:
                estado["consultas"] += 1
                nova = {"asyc": True, "fileName": NUM_PJ[:10] + "_1.pdf", "id": str(10 + estado["pedidos"]), "status": "0",
                        "mensagem": "<em>Exportar Processo</em>"}
                if estado["consultas"] > 1:
                    nova.update(status="1", url=portal + "download?token=novo", urlRemove=portal + "remove?token=novo")
                tarefas.append(nova)
            return route.fulfill(content_type="text/html; charset=iso-8859-1", body=json.dumps({"tarefas": tarefas}))
        else:
            inesperadas.append(req.url)
            return route.fulfill(status=404)
        route.fulfill(content_type="text/html; charset=utf-8",
                      body=f"<!DOCTYPE html><html><head><meta charset='utf-8'></head><body>{corpo}</body></html>")
    return responder


FORM_EP = (f'<form id="frmProcessosSelecionados" method="post" action="controlador.php?acao=agendar_geracao_arquivo_processo_completo'
           f'&num_processo=1&uf=PR"><input type="checkbox" id="chkMostrarListaDeEventosNaCapaDoProcesso">'
           f'<button type="button" id="btnGerar" onclick="this.form.submit()">Gerar Arquivo Completo</button></form>')


def responder_eproc(estado, inesperadas):
    tabela = ("<table><tr><th>Evento</th><th>Data</th><th>Descrição</th><th>Usuário</th><th>Documentos</th></tr>"
              "<tr><td>5</td><td>12/11/2026 16:14:16</td><td>Proferido despacho de mero expediente</td><td>Juízo</td>"
              "<td><a href='?acao=acessar_documento&doc=DESPADEC1'>DESPADEC1</a></td></tr>"
              "<tr><td>4</td><td>23/10/2026 17:11:24</td><td>Remetidos os Autos</td><td>Servidor</td>"
              "<td><a href='?acao=acessar_documento&doc=CERT1'>CERT1</a></td></tr>"
              "<tr><td>1</td><td>23/10/2026 14:35:00</td><td>Distribuído por sorteio</td><td>Advogado</td>"
              "<td><a href='?acao=acessar_documento&doc=INIC1'>INIC1</a> <a href='?acao=acessar_documento&doc=OUT2'>OUT2</a></td></tr></table>")

    def pronto():
        baixar = ("https://eproc1g-down.tjpr.jus.br/eproc/controlador.php?acao=download_completo_download_pronto_enviar"
                  "&file=/download72h/abc/PR-6001234_PARTE_1.PDF")
        return (f"<p>Status</p><p>DOCUMENTO COMPLETO GERADO COM SUCESSO.</p><p>Número de documentos originais: "
                f"{estado['documentos']}</p><p>Data de fim do processamento:     {estado['fim']}</p>"
                f"<a href='{baixar}'>BAIXAR ARQUIVO</a> <a href='controlador.php?acao=selecionar_processos_agendar_arquivo_"
                f"completo&num_processo=1&forcarNovaGeracao=sim&hash=f'>forçar nova geração de download completo</a>")

    def responder(route):
        req = route.request
        u = urlsplit(req.url)
        q = parse_qs(u.query)
        acao = q.get("acao", [""])[0]
        if u.hostname != "eproc1g.tjpr.jus.br":
            inesperadas.append(req.url)
            return route.abort()
        if acao == "painel_adv_listar":
            corpo = '<select id="selInfraUnidades"></select><a href="?acao=citacao_intimacao_prazo_aberto_listar">Processos com prazo em aberto</a>'
        elif acao == "citacao_intimacao_prazo_aberto_listar":
            estado["listas"] += 1
            corpo = f'<table><tr><th>Processo</th></tr><tr><td><a href="{URL_EP}2">{NUM_EP}</a></td></tr></table>'
        elif acao == "processo_selecionar":
            botao = "" if estado.get("sem_botao") else (
                "<button id='btnDownloadCompletoRS' onclick=\"location.href='controlador.php?acao=selecionar_processos_"
                "agendar_arquivo_completo&num_processo=1&sin_chave=N&hash=dc'\">Download Completo</button>")
            corpo = f"<title>{NUM_EP} :: eproc</title>{botao}{tabela}"
        elif acao == "acessar_documento":
            return route.fulfill(content_type="application/pdf", body=EP_DOC)
        elif acao == "selecionar_processos_agendar_arquivo_completo":
            if estado["falhar"]:
                corpo = "<h1>Erro</h1><p>Link expirado.</p>"
            elif "forcarNovaGeracao" in q or estado["modo"] == "formulario":
                estado["modo"] = "formulario"
                corpo = FORM_EP
            elif estado["modo"] == "gerando":
                estado["consultas"] += 1
                if estado["consultas"] >= 2:
                    estado.update(modo="pronto", fim=datetime.now().strftime("%d/%m/%Y %H:%M:%S"))
                corpo = "<p>Status</p><p>Gerando o arquivo do processo.</p>"
            else:
                corpo = pronto()
        elif acao == "agendar_geracao_arquivo_processo_completo":
            assert req.method == "POST"
            estado.update(agendamentos=estado["agendamentos"] + 1, modo="gerando", consultas=0)
            corpo = "<p>O download completo do processo foi agendado com sucesso.</p>"
        else:
            inesperadas.append(acao or req.url)
            return route.fulfill(status=404)
        route.fulfill(content_type="text/html; charset=utf-8",
                      body=f"<!DOCTYPE html><html><head><meta charset='utf-8'></head><body>{corpo}</body></html>")
    return responder


def preparar(nav, inicio, responder, conteudo):
    baixados, descartados = [], []

    def simular():
        nav._abrir()
        nav.ctx.route("**/*", responder)
        nav.page.goto(inicio)

    def baixar(url, caminho):
        baixados.append(url)
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_bytes(conteudo)

    nav._simular = simular
    nav._preparar = lambda forcar=False: {"logado": True}
    nav._baixar_exportacao = baixar
    nav._descartar_exportacao = descartados.append
    nav.executar("simular")
    return baixados, descartados


def coletar_pelo_pipeline(sistema, cliente, pipeline, pid):
    assert cliente.post("/api/processar", json={"ids": [pid], "modo": "coletar"}, headers=H).json()["enfileirados"]
    pipeline._coletar(pipeline.FILA_COLETA[sistema].get_nowait())
    return cliente.get(f"/api/processos/{pid}").json()


def testar_fluxos(dados):
    from app import db, main, pipeline, sistemas
    db.iniciar()
    for k, v in {"max_docs": "40", "coleta_modo": "exportacao", "exportacao_intervalo_ms": "200"}.items():
        db.cfg_gravar(k, v)
    cliente = TestClient(main.app)
    assert cliente.post("/api/setup", json={"nome": "Teste", "login": "teste", "senha": "123456"}, headers=H).is_success
    inesperadas = []

    # ---- Projudi: Exportar Processo › Tudo, tarefa assíncrona e documento fora da exportação
    estado_pj = {"pedidos": 0, "consultas": 0}
    nav = sistemas.navegador("projudi")
    baixados, descartados = preparar(nav, "https://projudi.tjpr.jus.br/projudi/usuario/mesaAdvogado.do",
                                     responder_projudi(estado_pj, inesperadas), PJ_PDF)
    try:
        pipeline.gravar_lista("projudi", [{"numero": NUM_PJ, "url": URL_PJ, "intimacoes": [{"evento": "Ato ordinatório"}]}], [], "t")
        pid = pipeline.listar_fila("projudi")[0]["id"]
        d = coletar_pelo_pipeline("projudi", cliente, pipeline, pid)
        assert d["status"] == "coletado", d["mensagem"]
        assert estado_pj["pedidos"] == 1 and baixados == ["https://portal.tjpr.jus.br/projudi-exportacao/api/download?token=novo"]
        assert descartados == ["https://portal.tjpr.jus.br/projudi-exportacao/api/remove?token=novo"]
        coleta = d["coleta"]
        assert coleta["origem"] == "exportacao" and coleta["paginas"] == 13
        refs = {x["ref"]: x for x in coleta["documentos"]}
        assert set(refs) == {"mov. 1.1", "mov. 1.2", "mov. 1.3", "mov. 2.1", "mov. 3.1", "mov. 4.1", "mov. 5.1"}
        assert refs["mov. 4.1"]["motivo"] == "desde o penúltimo ato decisório" and refs["mov. 4.1"]["integra"]
        assert refs["mov. 1.2"]["integra"] is False and refs["mov. 1.2"]["sem_texto"]
        arquivos = {a["tipo"]: a for a in d["arquivos"]}
        assert arquivos["processo_completo"]["rotulo"] == "Processo completo (.pdf)"
        assert cliente.get("/api/arquivos/" + arquivos["processo_completo"]["caminho"]).content == PJ_PDF
        md = cliente.get("/api/arquivos/" + arquivos["pacote"]["caminho"]).text
        assert "Executado não localizado" in md and "não coletados" not in md

        # Endereço da lista vencido (nova sessão): erro comum, para o pipeline reler a lista e repetir a exportação.
        opcoes = {"destino": str(Path(dados) / "pj-erros"), "intervaloExportacaoMs": 200}
        try:
            nav.executar("exportar", {"numero": NUM_PJ, "url": URL_PJ.replace("_tj=proc", "_tj=vencido"), "intimacoes": []}, opcoes)
        except sistemas.ErroExportacaoTribunal:
            raise AssertionError("Endereço vencido tratado como falha da própria exportação.") from None
        except sistemas.ErroSistema as exc:
            assert "não abriu a página do processo" in str(exc)
        else:
            raise AssertionError("Página de erro aceita como página do processo.")
        try:                                     # página do processo sem a opção: falha da exportação em si
            nav.executar("exportar", {"numero": NUM_PJ, "url": URL_PJ.replace("_tj=proc", "_tj=semexportar"), "intimacoes": []}, opcoes)
        except sistemas.ErroExportacaoTribunal as exc:
            assert "Exportar Processo" in str(exc)
        else:
            raise AssertionError("Processo sem a opção de exportação não foi recusado.")
    finally:
        nav.executar("sair")

    # ---- eproc: agenda o Download Completo, espera a geração, reaproveita o arquivo pronto e volta ao modo
    #      documento a documento quando a tela do Download Completo falha
    estado_ep = {"modo": "formulario", "consultas": 0, "agendamentos": 0, "documentos": 3, "fim": "", "falhar": False,
                 "listas": 0}
    nav = sistemas.navegador("eproc")
    baixados, _ = preparar(nav, "https://eproc1g.tjpr.jus.br/eproc/controlador.php?acao=painel_adv_listar",
                           responder_eproc(estado_ep, inesperadas), EP_PDF)
    try:
        pipeline.gravar_lista("eproc", [{"numero": NUM_EP, "url": URL_EP, "intimacoes": [{"evento": "Despacho"}]}], [], "t")
        pid = pipeline.listar_fila("eproc")[0]["id"]
        d = coletar_pelo_pipeline("eproc", cliente, pipeline, pid)
        assert d["status"] == "coletado", d["mensagem"]
        assert estado_ep["agendamentos"] == 1 and len(baixados) == 1 and "PARTE_1" in baixados[0]
        refs = {x["ref"]: x for x in d["coleta"]["documentos"]}
        assert set(refs) == {"evento 1, INIC1", "evento 1, OUT2", "evento 4, CERT1", "evento 5, DESPADEC1"}, refs
        assert refs["evento 4, CERT1"]["arquivo"] and d["coleta"]["origem"] == "exportacao"

        estado_ep["documentos"] = 4               # arquivo pronto, posterior ao último evento e completo: reaproveita
        r = nav.executar("exportar", {"numero": NUM_EP, "url": URL_EP, "intimacoes": []},
                         {"destino": str(Path(dados) / "reuso"), "intervaloExportacaoMs": 200})
        assert estado_ep["agendamentos"] == 1 and len(r["arquivos"]) == 1

        estado_ep.update(documentos=3, fim="01/11/2026 10:00:00")    # incompleto e antigo: força nova geração
        r = nav.executar("exportar", {"numero": NUM_EP, "url": URL_EP, "intimacoes": []},
                         {"destino": str(Path(dados) / "nova"), "intervaloExportacaoMs": 200})
        assert estado_ep["agendamentos"] == 2 and estado_ep["fim"] != "01/11/2026 10:00:00"

        estado_ep["falhar"] = True
        d = coletar_pelo_pipeline("eproc", cliente, pipeline, pid)
        assert d["status"] == "coletado", d["mensagem"]
        assert d["coleta"]["origem"] == "documentos" and estado_ep["listas"] >= 1
        assert d["coleta"]["avisos"][0].startswith("Não foi possível usar o processo completo gerado pelo tribunal")
        assert {x["ref"] for x in d["coleta"]["documentos"]} >= {"evento 5, DESPADEC1"}

        estado_ep.update(falhar=False, sem_botao=True)      # falha da exportação em si: sem reler a lista
        listas = estado_ep["listas"]
        d = coletar_pelo_pipeline("eproc", cliente, pipeline, pid)
        assert d["status"] == "coletado" and d["coleta"]["origem"] == "documentos", d["mensagem"]
        assert "Download Completo" in d["coleta"]["avisos"][0] and estado_ep["listas"] == listas
    finally:
        nav.executar("sair")

    proibido = sistemas.Navegador.__new__(sistemas.Navegador)
    proibido.sistema = "eproc"
    base = "https://eproc1g.tjpr.jus.br/eproc/controlador.php?acao="
    assert not proibido._proibido(base + "agendar_geracao_arquivo_processo_completo")
    assert not proibido._proibido(base + "selecionar_processos_agendar_arquivo_completo")
    assert proibido._proibido(base + "audiencia_agendar") and proibido._proibido(base + "intimacao_abrir")
    assert not inesperadas, inesperadas


def main_teste():
    with TemporaryDirectory() as dados:
        os.environ["VIAJUD_DADOS"] = dados
        testar_separacao(dados)
        testar_pacote(dados)
        testar_fluxos(dados)
    print("Exportação completa: separação, seleção, pacote, lista branca, coletores e pipeline verificados.")


if __name__ == "__main__":
    main_teste()
