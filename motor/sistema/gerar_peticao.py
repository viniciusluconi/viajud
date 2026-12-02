#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
gerar_peticao.py  |  v1.1 (17/11/2026)  |  Frutuoso & Luconi Advogados

Gera a peça em DOCX e PDF com o TIMBRADO OFICIAL do escritório a partir de um
arquivo de texto escrito em "marcação de peça" (especificação completa em
_INSTRUCOES/04_PADRAO_VISUAL_E_GERACAO_DO_PDF.md).

REGRA DO ESCRITÓRIO: o documento entregue sai PRONTO PARA PROTOCOLO. Ele nunca
contém notas, comentários, observações, destaques ou campos a preencher. Se o
texto tiver qualquer marcação desse tipo, o gerador BLOQUEIA a geração e lista
o que precisa ser resolvido. Notas e pendências vão somente no chat.

Uso:
  python3 gerar_peticao.py peca.txt --saida /mnt/user-data/outputs/Nome_Da_Peca
Opções:
  --timbrado CAMINHO     modelo do timbrado (.docx, PDF técnico ou .txt em base64)
  --sem-pdf              gera só o DOCX
  --previa               gera PNG da 1ª e da última página (em /tmp) para conferência visual
  --modelo-com-campos    SÓ quando o usuário pedir expressamente um MODELO EM BRANCO
                         para uso futuro (não é peça para protocolo)

Requisitos: python-docx, pypdf e LibreOffice (soffice). Se faltar algo:
  pip install python-docx pypdf pillow --break-system-packages
"""
import argparse, base64, datetime, os, re, shutil, subprocess, sys, tempfile, pathlib

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT, WD_ROW_HEIGHT_RULE
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.shared import Pt, Cm, Emu, Twips

VERSAO = "1.1"

# No Windows este script roda sem console (é filho do app). Sem isto, cada
# chamada ao soffice ou ao pdftoppm — que são programas de console — abriria uma
# janela preta na frente do usuário enquanto a peça é gerada.
SEM_JANELA = {"creationflags": 0x08000000} if os.name == "nt" else {}

CIDADE_PADRAO = "Cascavel"
FECHO_PADRAO = "Termos em que, pede deferimento."
SIGNATARIOS = {
    "erico": ("Érico Henrique Alves Frutuoso", "OAB/PR 76.850"),
    "vinicius": ("Vinicius Luconi", "OAB/PR 94.049"),
}
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
         "agosto", "setembro", "outubro", "novembro", "dezembro"]

# Marcações proibidas em documento para protocolo (notas, comentários, campos pendentes)
PROIBIDOS = [
    (re.compile(r"\[\s*(?:A\s+CONFIRMAR|CONFIRMAR|INSERIR|PREENCHER|CONFERIR|COMPLETAR|VERIFICAR|"
                r"INFORMAR|PENDENTE|NOTA|OBS|COMENT|ATEN[ÇC][ÃA]O|TODO|REVISAR|AJUSTAR|DEFINIR)[^\]]*\]", re.I),
     "campo/nota entre colchetes"),
    (re.compile(r"\[\s*(?:NOME|CPF|CNPJ|RG|ENDERE[ÇC]O|DATA|VALOR|N[ºO°]|N[ÚU]MERO|PROCESSO|PARTE)\b[^\]]*\]"),
     "campo a preencher entre colchetes"),
    (re.compile(r"\[\s*[●•_\s]*\]"), "campo vazio entre colchetes"),
    (re.compile(r"\$\{[^}]*\}"), "variável de modelo ${...}"),
    (re.compile(r"\b(?:mov\.?|movimento|evento|itens?|fls?\.?|p[áa]gs?\.?|n[ºo°])\s*X{2,}\b|\bX{2,}\.X+\b", re.I),
     "marcador XX a preencher"),
    (re.compile(r"R\$\s*0,00\s*\(zero\)", re.I), "valor de modelo «R$ 0,00 (zero)»"),
    (re.compile(r"^\s*(?:NOTAS?\s+PARA|NOTAS?\s*:|OBS\.?\s*:|OBSERVA[ÇC][ÃA]O\s*:|COMENT[ÁA]RIOS?\s*:|"
                r"PEND[ÊE]NCIAS?\s*:|ATEN[ÇC][ÃA]O\s*:)", re.I), "nota/observação no texto"),
    (re.compile(r"N[ÃA]O\s+PROTOCOLAR|CONFERIR\s+ANTES\s+DO\s+PROTOCOLO|^\s*(?:MINUTA|RASCUNHO)\b\s*[:\-–]?",
                re.I), "aviso interno (minuta/rascunho/não protocolar)"),
]

TABELA_PT = 8            # corpo das tabelas (planilha de débitos, cronologias)
TABELA_MARGEM = 57       # margem interna das células, em twips (0,1 cm) — tabela compacta
TABELA_TWIPS_CHAR = 92   # largura média de um caractere em Arial 8 pt, para dimensionar as colunas

RECUO = Cm(2)            # recuo de 1ª linha dos parágrafos (1134 twips do modelo)
RECUO_CITACAO = Cm(5)    # recuo esquerdo das citações
LINHA = 1.3              # entrelinhas do modelo (312/240)
BRANCO = Pt(18)          # uma linha em branco (Arial 12 x 1,3)


# --------------------------------------------------------------------------- #
# 1. Timbrado
# --------------------------------------------------------------------------- #
RAIZES = ["/mnt/project", "/mnt/user-data/uploads", "/mnt/user-data", "/mnt/data",
          "/mnt", os.getcwd(), os.path.expanduser("~")]
IGNORAR = ("proc", "sys", "node_modules", ".git", "site-packages", "__pycache__", "outputs")


def localizar_timbrado(explicito=None):
    if explicito:
        if not os.path.exists(explicito):
            sys.exit(f"ERRO: timbrado não encontrado em {explicito}")
        return explicito
    achados, vistos = [], set()
    for raiz in RAIZES:
        if not os.path.isdir(raiz):
            continue
        base = raiz.rstrip(os.sep).count(os.sep)
        for dirpath, dirnames, filenames in os.walk(raiz):
            if dirpath.count(os.sep) - base >= 4:
                dirnames[:] = []
            dirnames[:] = [d for d in dirnames if d not in IGNORAR
                           and not d.startswith(("peticao_", "lo_perfil_", "."))]
            for f in filenames:
                fl = f.lower()
                if "timbrado" in fl and fl.endswith((".pdf", ".docx", ".txt")):
                    caminho = os.path.realpath(os.path.join(dirpath, f))
                    if caminho not in vistos:
                        vistos.add(caminho)
                        achados.append(caminho)
    if not achados:
        sys.exit("ERRO: timbrado não encontrado. Ele fica nos arquivos do projeto "
                 "(_SISTEMA/timbrado_oficial_base64_NAO_EXCLUIR.txt, montado em /mnt/project). "
                 "Se o projeto não estiver montado, peça ao usuário que anexe o arquivo "
                 "Timbrado_Frutuoso_Luconi.docx na conversa e rode de novo com --timbrado CAMINHO.")

    def prioridade(c):
        n = os.path.basename(c).lower()
        return (0 if "oficial" in n else 1, {".docx": 0, ".txt": 1, ".pdf": 2}[os.path.splitext(n)[1]], len(c))
    for c in sorted(achados, key=prioridade):
        if c.lower().endswith(".docx") and not _zip_valido(c):
            continue  # cópia em texto de um .docx (ex.: espelho do projeto) não serve
        return c
    sys.exit("ERRO: só foram achadas cópias inválidas do timbrado: " + ", ".join(achados))


def _zip_valido(caminho):
    try:
        with open(caminho, "rb") as fh:
            return fh.read(2) == b"PK"
    except OSError:
        return False


def obter_modelo(caminho, tmp):
    """Devolve o caminho de um .docx com o timbrado (cabeçalho, rodapé e estilos)."""
    nome = caminho.lower()
    if nome.endswith(".docx"):
        return caminho
    destino = os.path.join(tmp, "modelo_timbrado.docx")
    if nome.endswith(".txt"):
        texto = open(caminho, encoding="utf-8", errors="ignore").read()
        m = re.search(r"-----BEGIN TIMBRADO DOCX BASE64-----(.*?)-----END TIMBRADO DOCX BASE64-----", texto, re.S)
        if not m:
            sys.exit(f"ERRO: {caminho} não contém o bloco base64 do timbrado.")
        with open(destino, "wb") as fh:
            fh.write(base64.b64decode(re.sub(r"\s+", "", m.group(1))))
        return destino
    from pypdf import PdfReader  # PDF técnico com o .docx anexado
    leitor = PdfReader(caminho)
    try:
        anexos = leitor.attachments or {}
    except Exception:
        anexos = {}
    for nome_anexo, conteudo in anexos.items():
        if nome_anexo.lower().endswith(".docx"):
            dados = conteudo[0] if isinstance(conteudo, (list, tuple)) else conteudo
            with open(destino, "wb") as fh:
                fh.write(dados)
            return destino
    return reconstruir_modelo(leitor, tmp)


def reconstruir_modelo(leitor, tmp):
    """Plano B: recria o modelo a partir das duas imagens do timbrado contidas no PDF."""
    imagens = []
    for img in leitor.pages[0].images:
        try:
            pil = img.image.convert("RGBA")
        except Exception:
            continue
        px = pil.resize((200, max(1, int(200 * pil.height / pil.width)))).tobytes()
        escuros = sum(1 for k in range(0, len(px), 4)
                      if px[k + 3] > 128 and px[k] + px[k + 1] + px[k + 2] < 200)
        imagens.append((escuros / (len(px) / 4), pil))
    if len(imagens) < 2:
        sys.exit("ERRO: o PDF do timbrado não contém o modelo anexado nem as duas imagens.")
    imagens.sort(key=lambda t: t[0])
    caminho_logo, caminho_rod = os.path.join(tmp, "logo.png"), os.path.join(tmp, "rodape.png")
    imagens[0][1].save(caminho_logo)
    imagens[-1][1].save(caminho_rod)

    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Twips(11906), Twips(16838)
    for lado in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(sec, lado, Twips(1418))
    sec.header_distance = sec.footer_distance = Twips(709)
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = "Arial", Pt(12)
    normal.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "Arial")
    pf = normal.paragraph_format
    pf.space_before, pf.space_after, pf.line_spacing = Pt(0), Pt(0), LINHA
    pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p = sec.header.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.line_spacing = 1.0
    p.add_run().add_picture(caminho_logo, width=Emu(2340000))
    sec.header.add_paragraph()
    rod = sec.footer
    for _ in range(3):
        rod.add_paragraph()
    run = rod.paragraphs[-1].add_run()
    run.add_picture(caminho_rod, width=Emu(7559747))
    inline = run._r.find(".//" + qn("wp:inline"))
    grafico = inline.find(qn("a:graphic"))
    ext = inline.find(qn("wp:extent"))
    ancora = parse_xml(
        '<wp:anchor xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
        'distT="0" distB="0" distL="114300" distR="114300" simplePos="0" relativeHeight="251658240" '
        'behindDoc="0" locked="0" layoutInCell="1" allowOverlap="1"><wp:simplePos x="0" y="0"/>'
        '<wp:positionH relativeFrom="column"><wp:posOffset>-898525</wp:posOffset></wp:positionH>'
        '<wp:positionV relativeFrom="paragraph"><wp:posOffset>-627380</wp:posOffset></wp:positionV>'
        f'<wp:extent cx="{ext.get("cx")}" cy="{ext.get("cy")}"/><wp:effectExtent l="0" t="0" r="0" b="0"/>'
        '<wp:wrapNone/><wp:docPr id="1488456907" name="Rodape"/><wp:cNvGraphicFramePr/></wp:anchor>')
    ancora.append(grafico)
    inline.getparent().replace(inline, ancora)
    destino = os.path.join(tmp, "modelo_reconstruido.docx")
    doc.save(destino)
    return destino


# --------------------------------------------------------------------------- #
# 2. Leitura da marcação
# --------------------------------------------------------------------------- #
def data_extenso(d=None):
    d = d or datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-3))).date()
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


TITULOS_CONTATOS = {"ENDERECO": "Endereços", "TELEFONE": "Telefones"}
DIRETIVAS_BLOCO = ("ENDERECAMENTO", *TITULOS_CONTATOS, "AUTOS", "PREAMBULO", "TITULO", "CENTRO", "SEMRECUO",
                   "RECUO", "QUEBRA", "ESPACO", "ENCERRAMENTO", "ANEXO")
DIRETIVAS_CFG = ("FECHO", "CIDADE", "DATA", "LOCALDATA", "ASSINATURA")


def ler_marcacao(texto):
    cfg = {"fecho": FECHO_PADRAO, "cidade": CIDADE_PADRAO, "data": None,
           "localdata": None, "assinatura": "ambos"}
    blocos = []
    for n, bruta in enumerate(texto.replace("\r\n", "\n").split("\n"), 1):
        linha = bruta.strip()
        if not linha:
            continue
        if linha.count("**") % 2:
            print(f"AVISO: linha {n} tem '**' sem par (negrito não fechado): {linha[:60]}", file=sys.stderr)
        if linha.startswith("|"):
            celulas = [c.strip() for c in linha.strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in celulas if c):
                continue
            if blocos and blocos[-1][0] == "TABELA":
                blocos[-1][1].append(celulas)
            else:
                blocos.append(("TABELA", [celulas]))
            continue
        m = re.match(r"^@([A-ZÇÃÉÍÓÚ_]+)\s*:?\s*(.*)$", linha, re.I)
        if m:
            chave = m.group(1).upper().replace("Ç", "C").replace("Ã", "A")
            valor = m.group(2).strip()
            if chave in DIRETIVAS_CFG:
                cfg[chave.lower()] = valor
            elif chave in DIRETIVAS_BLOCO:
                if chave in TITULOS_CONTATOS and not valor:
                    continue
                blocos.append((chave, valor))
            else:
                print(f"AVISO: diretiva desconhecida ignorada: @{m.group(1)}", file=sys.stderr)
            continue
        if linha.startswith("###"):
            blocos.append(("H3", linha.lstrip("#").strip()))
        elif linha.startswith("##"):
            blocos.append(("H2", linha.lstrip("#").strip()))
        elif linha.startswith("#"):
            blocos.append(("H1", linha.lstrip("#").strip()))
        elif linha.startswith(">"):
            blocos.append(("CITACAO", linha.lstrip(">").strip()))
        else:
            blocos.append(("P", linha))
    return cfg, blocos


def checar_protocolo(cfg, blocos):
    """Devolve a lista de marcações proibidas (notas, comentários, campos pendentes)."""
    textos = []
    for tipo, valor in blocos:
        if tipo == "TABELA":
            textos += [c for linha in valor for c in linha]
        elif isinstance(valor, str):
            textos.append(valor)
    textos += [cfg.get("fecho") or "", cfg.get("localdata") or "", cfg.get("data") or ""]
    achados = []
    for t in textos:
        for rx, motivo in PROIBIDOS:
            for m in rx.finditer(t):
                achados.append(f"{motivo}: «{m.group(0).strip()[:70]}» em: {t[:90]}")
    return list(dict.fromkeys(achados))


# --------------------------------------------------------------------------- #
# 3. Montagem do DOCX
# --------------------------------------------------------------------------- #
TOKEN = re.compile(r"(\*\*\*.+?\*\*\*|\*\*.+?\*\*|(?<![\w*])\*(?!\s).+?(?<!\s)\*(?![\w*]))")


def fonte(run, tamanho=None):
    run.font.name = "Arial"
    rf = run._element.get_or_add_rPr().get_or_add_rFonts()
    rf.set(qn("w:eastAsia"), "Arial")
    rf.set(qn("w:cs"), "Arial")
    if tamanho:
        run.font.size = Pt(tamanho)


NBSP = re.compile(r"(R\$|§§?|n[ºo°]|arts?\.)\s+(?=[\d\w])", re.I)


def escrever(par, texto, negrito=False, italico=False, tamanho=None, caixa_alta=False):
    texto = NBSP.sub(lambda m: m.group(1) + " ", texto)  # evita quebrar "R$ | 1.230,55", "§ | 2º"
    for parte in TOKEN.split(texto):
        if not parte:
            continue
        b, i, t = negrito, italico, parte
        if parte.startswith("***") and parte.endswith("***") and len(parte) > 6:
            b, i, t = True, True, parte[3:-3]
        elif parte.startswith("**") and parte.endswith("**") and len(parte) > 4:
            b, t = True, parte[2:-2]
        elif parte.startswith("*") and parte.endswith("*") and len(parte) > 2:
            i, t = True, parte[1:-1]
        r = par.add_run(t.upper() if caixa_alta else t)
        r.bold, r.italic = b or None, i or None
        fonte(r, tamanho)


def paragrafo(doc, alinhamento=WD_ALIGN_PARAGRAPH.JUSTIFY, primeira=None, esquerda=None,
              antes=Pt(0), depois=BRANCO, linha=LINHA, junto=False):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.alignment = alinhamento
    pf.first_line_indent = primeira
    pf.left_indent = esquerda
    pf.space_before, pf.space_after, pf.line_spacing = antes, depois, linha
    pf.keep_with_next = junto or None
    pf.widow_control = True
    return p


def _sem_bordas(tab, margens=True):
    tblpr = tab._tbl.tblPr
    bordas = OxmlElement("w:tblBorders")
    for lado in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{lado}")
        e.set(qn("w:val"), "none"); e.set(qn("w:sz"), "0"); e.set(qn("w:space"), "0"); e.set(qn("w:color"), "auto")
        bordas.append(e)
    tblpr.append(bordas)
    if margens:
        mar = OxmlElement("w:tblCellMar")
        for lado, v in (("top", "108"), ("left", "0"), ("right", "0")):
            e = OxmlElement(f"w:{lado}"); e.set(qn("w:w"), v); e.set(qn("w:type"), "dxa"); mar.append(e)
        tblpr.append(mar)


def bloco_assinatura(doc, quem):
    quem = (quem or "ambos").strip().lower().replace("é", "e")
    if quem in ("nenhuma", "nenhum", "sem"):
        return
    chaves = ["erico", "vinicius"] if quem in ("ambos", "os dois", "todos") else \
        [k for k in SIGNATARIOS if k in quem] or ["erico", "vinicius"]
    larguras = [Twips(5103), Twips(3913)] if len(chaves) == 2 else [Twips(9016)]
    tab = doc.add_table(rows=1, cols=len(chaves))
    tab.alignment = WD_TABLE_ALIGNMENT.CENTER
    tab.autofit = False
    _sem_bordas(tab)
    linha = tab.rows[0]
    linha.height, linha.height_rule = Twips(907), WD_ROW_HEIGHT_RULE.AT_LEAST
    linha._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    for celula, chave, largura in zip(linha.cells, chaves, larguras):
        celula.width = largura
        celula.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.BOTTOM
        nome, oab = SIGNATARIOS[chave]
        for p, t in ((celula.paragraphs[0], nome), (celula.add_paragraph(), oab)):
            pf = p.paragraph_format
            pf.alignment = WD_ALIGN_PARAGRAPH.CENTER
            pf.space_after, pf.line_spacing = Pt(0), 1.0
            r = p.add_run(t); r.bold = True; fonte(r, 12)


NUMERICO = re.compile(r"^(?:\(-\)\s*|-\s*)?(R\$\s*)?[-+]?[\d.]+(,\d+)?\s*%?$")


def tabela(doc, linhas):
    """Tabela simples (cálculos, cronologias). 1ª linha = cabeçalho em negrito."""
    ncol = max(len(l) for l in linhas)
    tab = doc.add_table(rows=len(linhas), cols=ncol)
    tab.alignment = WD_TABLE_ALIGNMENT.CENTER
    bordas = OxmlElement("w:tblBorders")
    for lado in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{lado}")
        e.set(qn("w:val"), "single"); e.set(qn("w:sz"), "4"); e.set(qn("w:space"), "0"); e.set(qn("w:color"), "808080")
        bordas.append(e)
    # Margens internas estreitas: é o que deixa a tabela compacta de verdade,
    # porque o padrão do Word reserva 0,19 cm de cada lado em toda célula.
    margens = OxmlElement("w:tblCellMar")
    for lado, valor in (("top", 0), ("left", TABELA_MARGEM), ("bottom", 0), ("right", TABELA_MARGEM)):
        e = OxmlElement(f"w:{lado}")
        e.set(qn("w:w"), str(valor)); e.set(qn("w:type"), "dxa")
        margens.append(e)
    tab._tbl.tblPr.append(bordas)
    tab._tbl.tblPr.append(margens)
    # Larguras pelo conteúdo, em vez de colunas iguais: cada coluna recebe ao menos a largura da sua maior palavra
    # (nada de "Condenaç-ão"); o espaço que sobra vai para as colunas de texto mais longo.
    total, folga = 9016, 2 * TABELA_MARGEM + 40
    minimos, preferidos = [], []
    for j in range(ncol):
        textos = [linha[j].replace("*", "") for linha in linhas if j < len(linha)]
        palavra = max([len(w) for t in textos for w in t.split()] or [1])
        corpo = max([len(t) for t in textos[1:]] or [0])
        minimos.append(TABELA_TWIPS_CHAR * palavra + folga)
        preferidos.append(max(TABELA_TWIPS_CHAR * min(corpo, 40) + folga, minimos[-1]))
    if sum(preferidos) <= total:
        larguras = [w * total / sum(preferidos) for w in preferidos]
    elif sum(minimos) <= total:
        extra = sum(preferidos) - sum(minimos)
        larguras = [m + (pr - m) * (total - sum(minimos)) / extra for m, pr in zip(minimos, preferidos)]
    else:
        larguras = [m * total / sum(minimos) for m in minimos]
    tab.autofit = False
    for j, largura in enumerate(larguras):
        tab.columns[j].width = Twips(int(largura))
        for celula in tab.columns[j].cells:
            celula.width = Twips(int(largura))
    junta_tudo = len(linhas) <= 15          # tabela curta: não se divide entre páginas
    for i, linha in enumerate(linhas):
        trpr = tab.rows[i]._tr.get_or_add_trPr()
        trpr.append(OxmlElement("w:cantSplit"))
        if i == 0:
            trpr.append(OxmlElement("w:tblHeader"))   # repete o cabeçalho em cada página
        for j in range(ncol):
            texto = linha[j] if j < len(linha) else ""
            cel = tab.cell(i, j)
            p = cel.paragraphs[0]
            pf = p.paragraph_format
            pf.space_before, pf.space_after, pf.line_spacing = Pt(0), Pt(0), 1.0
            pf.keep_with_next = (i == 0 or (junta_tudo and i < len(linhas) - 1)) or None
            pf.alignment = (WD_ALIGN_PARAGRAPH.CENTER if i == 0 else
                            WD_ALIGN_PARAGRAPH.RIGHT if NUMERICO.match(texto.replace("*", "")) else
                            WD_ALIGN_PARAGRAPH.LEFT)
            escrever(p, texto, negrito=(i == 0), tamanho=TABELA_PT)
            if i == 0:
                sombra = OxmlElement("w:shd")
                sombra.set(qn("w:val"), "clear"); sombra.set(qn("w:color"), "auto"); sombra.set(qn("w:fill"), "E7EAF0")
                cel._tc.get_or_add_tcPr().append(sombra)
    paragrafo(doc, depois=Pt(0))


def encerramento(doc, cfg):
    if cfg["fecho"].strip().lower() not in ("nenhum", "nenhuma", "sem"):
        escrever(paragrafo(doc, WD_ALIGN_PARAGRAPH.CENTER, junto=True), cfg["fecho"])
    ld = cfg["localdata"]
    if not (ld and ld.strip().lower() in ("nenhum", "nenhuma", "sem")):
        if not ld:
            ld = f'{cfg["cidade"] or CIDADE_PADRAO}, {cfg["data"] or data_extenso()}.'
        escrever(paragrafo(doc, WD_ALIGN_PARAGRAPH.CENTER, junto=True), ld)
    bloco_assinatura(doc, cfg["assinatura"])


def _secao_sem_timbrado(sec):
    """Cabeçalho e rodapé vazios na seção (o demonstrativo de cálculo sai sem o timbrado)."""
    for parte in (sec.header, sec.footer, sec.first_page_header, sec.first_page_footer,
                  sec.even_page_header, sec.even_page_footer):
        parte.is_linked_to_previous = False
        for el in list(parte._element):
            parte._element.remove(el)
        parte._element.append(OxmlElement("w:p"))


def montar(blocos, cfg, modelo, destino_docx, sem_timbrado=False):
    doc = Document(modelo)
    if sem_timbrado:
        for sec in doc.sections:
            _secao_sem_timbrado(sec)
    corpo = doc.element.body
    for el in list(corpo):
        if el.tag != qn("w:sectPr"):
            corpo.remove(el)
    tipos = [b[0] for b in blocos]
    encerrou_no_fim = False
    ja_encerrou = anexo = False
    for idx, (tipo, texto) in enumerate(blocos):
        prox = tipos[idx + 1] if idx + 1 < len(tipos) else None
        encerrou_no_fim = False
        if tipo == "ENDERECAMENTO":
            escrever(paragrafo(doc, depois=BRANCO * 3), texto, negrito=True, caixa_alta=True)
        elif tipo in TITULOS_CONTATOS:
            if idx == 0 or tipos[idx - 1] != tipo:
                titulo = paragrafo(doc, primeira=RECUO, depois=Pt(0), junto=True)
                escrever(titulo, TITULOS_CONTATOS[tipo], negrito=True)
            item = paragrafo(doc, primeira=RECUO, depois=Pt(0) if prox == tipo else BRANCO)
            escrever(item, texto)
        elif tipo == "AUTOS":
            t = texto if re.match(r"^(autos|processo|recurso|agravo|apela|cumprimento|execu)", texto, re.I) \
                else f"Autos nº {texto}"
            escrever(paragrafo(doc, depois=Pt(0) if prox == "AUTOS" else BRANCO * 3), t, negrito=True)
        elif tipo == "PREAMBULO":
            escrever(paragrafo(doc, primeira=RECUO), texto)
        elif tipo == "TITULO":
            escrever(paragrafo(doc, WD_ALIGN_PARAGRAPH.CENTER, junto=True), texto.replace("**", ""),
                     negrito=True, caixa_alta=True)
        elif tipo in ("H1", "H2", "H3"):
            p = paragrafo(doc, WD_ALIGN_PARAGRAPH.LEFT, esquerda=RECUO,
                          antes=BRANCO if tipo == "H1" else Pt(0), junto=True)
            escrever(p, texto.replace("**", ""), negrito=True, italico=(tipo == "H3"), caixa_alta=(tipo == "H1"))
        elif tipo == "CITACAO":
            escrever(paragrafo(doc, esquerda=RECUO_CITACAO, depois=Pt(6) if prox == "CITACAO" else BRANCO),
                     texto, tamanho=10)
        elif tipo == "CENTRO":
            escrever(paragrafo(doc, WD_ALIGN_PARAGRAPH.CENTER, depois=Pt(0) if prox == "CENTRO" else BRANCO), texto)
        elif tipo in ("SEMRECUO", "RECUO"):
            escrever(paragrafo(doc, esquerda=RECUO if tipo == "RECUO" else None,
                               depois=Pt(0) if prox == tipo else BRANCO), texto)
        elif tipo == "QUEBRA" and anexo and len(doc.sections) == 1:
            # O demonstrativo anexado à peça começa numa seção nova, sem o cabeçalho e o rodapé do timbrado.
            nova = doc.add_section(WD_SECTION.NEW_PAGE)
            _secao_sem_timbrado(nova)
        elif tipo == "QUEBRA":
            doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        elif tipo == "ESPACO":
            paragrafo(doc, depois=Pt(0))
        elif tipo == "TABELA":
            tabela(doc, texto)
        elif tipo == "ENCERRAMENTO":
            encerramento(doc, cfg)
            encerrou_no_fim = ja_encerrou = True
        elif tipo == "ANEXO":
            # fecha a peça aqui; o que vier depois (demonstrativo de cálculo) é anexo, sem novo fecho
            if not ja_encerrou:
                encerramento(doc, cfg)
            ja_encerrou = anexo = True
        else:
            escrever(paragrafo(doc, primeira=RECUO), texto)
    if not encerrou_no_fim and not anexo:
        encerramento(doc, cfg)
    cp = doc.core_properties
    cp.author = cp.last_modified_by = "Frutuoso & Luconi Advogados"
    cp.comments = ""
    cp.title = cp.subject = cp.keywords = ""
    doc.save(destino_docx)


# --------------------------------------------------------------------------- #
# 4. PDF e prévia
# --------------------------------------------------------------------------- #
def para_pdf(docx, pasta):
    soffice = os.environ.get("SOFFICE") or shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:  # caminhos padrão no Windows e no macOS
        # No Windows, soffice.com é a versão de console: só termina quando a conversão acaba.
        programas = [os.environ.get(v) for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        programas = [x for x in programas if x] or [r"C:\Program Files"]
        janelas = [os.path.join(x, "LibreOffice", "program", nome)
                   for nome in ("soffice.com", "soffice.exe") for x in programas]
        for c in (*janelas, "/Applications/LibreOffice.app/Contents/MacOS/soffice"):
            if os.path.isfile(c):
                soffice = c
                break
    if not soffice:
        sys.exit("ERRO: LibreOffice (soffice) não encontrado; o DOCX foi gerado, mas o PDF não.")
    perfil = tempfile.mkdtemp(prefix="lo_perfil_")
    subprocess.run([soffice, f"-env:UserInstallation={pathlib.Path(perfil).as_uri()}", "--headless",
                    "--convert-to", "pdf", "--outdir", pasta, docx],
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=240, **SEM_JANELA)
    pdf = os.path.join(pasta, os.path.splitext(os.path.basename(docx))[0] + ".pdf")
    if not os.path.exists(pdf):
        sys.exit("ERRO: a conversão para PDF falhou.")
    return pdf


def previa(pdf):
    if not shutil.which("pdftoppm"):
        return []
    from pypdf import PdfReader
    n = len(PdfReader(pdf).pages)
    pasta = tempfile.mkdtemp(prefix="previa_")
    saidas = []
    for pg in sorted({1, n}):
        alvo = os.path.join(pasta, f"pagina_{pg}")
        subprocess.run(["pdftoppm", "-r", "60", "-png", "-singlefile", "-f", str(pg), "-l", str(pg), pdf, alvo],
                       **SEM_JANELA)
        if os.path.exists(alvo + ".png"):
            saidas.append(alvo + ".png")
    return saidas


def main():
    ap = argparse.ArgumentParser(description="Gera peça com o timbrado Frutuoso & Luconi")
    ap.add_argument("entrada", help="arquivo .txt com a marcação da peça")
    ap.add_argument("--saida", required=True, help="caminho de saída sem extensão")
    ap.add_argument("--timbrado", help="modelo do timbrado (.docx, PDF técnico ou .txt base64)")
    ap.add_argument("--sem-pdf", action="store_true")
    ap.add_argument("--previa", action="store_true")
    ap.add_argument("--modelo-com-campos", action="store_true")
    ap.add_argument("--sem-timbrado", action="store_true",
                    help="sem o cabeçalho e o rodapé do timbrado (demonstrativo de cálculo em arquivo próprio)")
    a = ap.parse_args()

    with open(a.entrada, encoding="utf-8") as fh:
        cfg, blocos = ler_marcacao(fh.read())
    if not blocos:
        sys.exit("ERRO: o arquivo de entrada está vazio.")
    problemas = checar_protocolo(cfg, blocos)
    if problemas and not a.modelo_com_campos:
        print("BLOQUEADO: a peça contém notas, comentários ou campos pendentes. Documento entregue "
              "deve estar PRONTO PARA PROTOCOLO. Resolva no chat (pergunte ao usuário o dado que falta "
              "ou reescreva o trecho sem depender dele) e gere de novo:", file=sys.stderr)
        for p in problemas:
            print(f"  - {p}", file=sys.stderr)
        sys.exit(2)

    pasta = os.path.dirname(os.path.abspath(a.saida)) or "."
    os.makedirs(pasta, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="peticao_")
    timbrado = localizar_timbrado(a.timbrado)
    modelo = obter_modelo(timbrado, tmp)
    docx = os.path.abspath(a.saida) + ".docx"
    montar(blocos, cfg, modelo, docx, sem_timbrado=a.sem_timbrado)
    print(f"Timbrado: {timbrado}")
    print(f"DOCX: {docx}")
    if not a.sem_pdf:
        pdf = para_pdf(docx, pasta)
        from pypdf import PdfReader
        print(f"PDF:  {pdf}  ({len(PdfReader(pdf).pages)} páginas)")
        if a.previa:
            for img in previa(pdf):
                print(f"Prévia (não entregar): {img}")
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
