"""Exportação completa do processo pelo próprio sistema do tribunal.

- Projudi: "Exportar Processo ▼ › Tudo" gera um PDF único (capa, uma página por movimentação e todos os arquivos);
- eproc: "Download Completo" gera um PDF unificado (capa, lista de eventos, separadoras e documentos), em partes
  quando passa do tamanho escolhido.

Aqui o PDF é separado por documento usando o rodapé que o sistema imprime em todas as páginas, inclusive nas
escaneadas, e conferido com o índice lido na página do processo:
- Projudi: "PROJUDI - Processo: … - Ref. mov. 12.3 - Assinado …" e "dd/mm/aaaa: MOVIMENTO. Arq: Rótulo";
- eproc:   "Processo 0000000-00.0000.0.00.0000/PR, Evento 5, DESPADEC1, Página 1".
"""
import io
import re
from collections import OrderedDict
from urllib.parse import parse_qs, urlsplit

from pypdf import PdfReader, PdfWriter
from pypdf.generic import ContentStream, DictionaryObject, NameObject

from .config import TRIBUNAIS_EPROC, eh_eproc

# Onde o eproc entrega o PDF do processo completo: o "controlador.php" do eproc (no TJ, em /eproc/; na Justiça
# Federal, em /eprocV2/), nos endereços de download do tribunal (config.TRIBUNAIS_EPROC).
CAMINHOS_DOWNLOAD_EPROC = ("/eproc/controlador.php", "/eprocV2/controlador.php", "/controlador.php")

RE_REF_PROJUDI = re.compile(r"Ref\.\s*mov\.\s*(\d+)\.(\d+)")
RE_ARQ_PROJUDI = re.compile(r"Arq:\s*(.+?)\s*$", re.M)
RE_ERRO_PROJUDI = re.compile(r"Erro ao adicionar documento", re.I)
RE_RODAPE_EPROC = re.compile(r"Processo\s+[\d.\-]+/[A-Z]{2},\s*Evento\s+(\d+),\s*([A-Za-z0-9_]+),\s*P[áa]gina\s+\d+")
RE_MARCADOR_PROJUDI = re.compile(r"^(\d+)\.(\d+)\s+(.+?)(?:\s+-\s+[^-]+\.(?:pdf|p7s|html?|docx?|jpe?g|png)\S*)?\s*$", re.I)
RE_MARCADOR_EPROC = re.compile(r"^Evento\s+(\d+)\s*-\s*Doc\.\s*(\d+)\s*-\s*(.+?)\s*$", re.I)

# Linhas de carimbo repetidas em cada página: saem do texto útil e ficam uma única vez no fim do documento.
CARIMBO = re.compile(
    r"^\s*(?:Documento assinado digitalmente, conforme MP n.*|Valida[çc][ãa]o deste em https?://\S*projudi.*|"
    r"PROJUDI - Processo: .*|\d{2}/\d{2}/\d{4}: [^a-z]{3,}?\.(?:\s*Arq: .*)?|P[áa]gina \d[\d.]*|"
    r"Processo\s+[\d.\-]+/[A-Z]{2},\s*Evento\s+\d+,\s*[A-Za-z0-9_]+,\s*P[áa]gina\s+\d+)\s*$")   # sem re.I: [^a-z] = maiúsculas
GUARDAR_UMA_VEZ = re.compile(r"^\s*(?:PROJUDI - Processo: .*Assinado .*|\d{2}/\d{2}/\d{4}: .*Arq: .*)\s*$")


class ErroExportacao(RuntimeError):
    pass


# --------------------------------------------------------------- endereços
def url_permitida(sistema, url, remover=False):
    """Lista branca dos downloads feitos pelo servidor (o arquivo não passa pela página do tribunal)."""
    try:
        u = urlsplit(url)
    except ValueError:
        return False
    if u.scheme != "https" or u.username or u.password or u.port:
        return False
    if sistema == "projudi":
        caminho = "/projudi-exportacao/api/remove" if remover else "/projudi-exportacao/api/download"
        return u.hostname == "portal.tjpr.jus.br" and u.path == caminho and bool(parse_qs(u.query).get("token"))
    if eh_eproc(sistema) and not remover:
        q = parse_qs(u.query)
        return (u.hostname in TRIBUNAIS_EPROC[sistema]["download"] and u.path in CAMINHOS_DOWNLOAD_EPROC
                and q.get("acao") == ["download_completo_download_pronto_enviar"]
                and (q.get("file") or [""])[0].startswith("/download72h/") and ".." not in q["file"][0])
    return False


# ------------------------------------------------------------------- texto
def limpar_texto(texto):
    """Texto do documento sem as linhas de carimbo de cada página. Devolve (texto, linhas_de_carimbo_unicas)."""
    uteis, carimbos = [], []
    for linha in (texto or "").splitlines():
        if CARIMBO.match(linha):
            if GUARDAR_UMA_VEZ.match(linha) and linha.strip() not in carimbos:
                carimbos.append(linha.strip())
            continue
        uteis.append(linha)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(uteis)).strip(), carimbos


def sem_texto(texto, paginas=1):
    """PDF sem texto aproveitável (escaneado): o carimbo do tribunal não conta como conteúdo."""
    util, _ = limpar_texto(texto)
    util = re.sub(r"\s+", "", util)
    return len(util) < max(40, 30 * max(1, paginas))


def _texto_pagina(pagina):
    try:
        return pagina.extract_text() or ""
    except Exception:  # noqa: BLE001 - página com fonte ou imagem problemática
        return ""


def _marcadores(leitor):
    saida = []

    def percorrer(itens):
        for it in itens:
            if isinstance(it, list):
                percorrer(it)
                continue
            try:
                saida.append((str(it.title or "").strip(), leitor.get_destination_page_number(it)))
            except Exception:  # noqa: BLE001
                continue
    try:
        percorrer(leitor.outline)
    except Exception:  # noqa: BLE001
        pass
    return saida


# ---------------------------------------------------------------- separação
def separar(sistema, arquivos):
    """Separa os PDFs exportados (na ordem das partes) em documentos.

    Devolve {"documentos": OrderedDict(id -> {"paginas": [(parte, indice)], "textos": [...], "rotulo", "tipo"}),
             "paginas": total, "erros": páginas de erro do tribunal}.
    """
    leitores, docs, tipos, rotulos = [], OrderedDict(), {}, {}
    total = erros = 0
    for parte, caminho in enumerate(arquivos):
        try:
            leitor = PdfReader(str(caminho))
            paginas = leitor.pages
            len(paginas)
        except Exception as e:  # noqa: BLE001
            raise ErroExportacao(f"O arquivo exportado não pôde ser lido ({e.__class__.__name__}).") from None
        leitores.append(leitor)
        for titulo, _pg in _marcadores(leitor):
            if sistema == "projudi" and (m := RE_MARCADOR_PROJUDI.match(titulo)) and m.group(2) != "0":
                rotulos.setdefault(f"{int(m.group(1))}.{int(m.group(2))}", m.group(3).strip())
            elif eh_eproc(sistema) and (m := RE_MARCADOR_EPROC.match(titulo)):
                tipos[(int(m.group(1)), int(m.group(2)))] = m.group(3).strip()
        pendentes = []          # páginas sem rodapé: ficam com o documento se ele continuar depois delas
        anterior = None
        for indice, pagina in enumerate(paginas):
            total += 1
            texto = _texto_pagina(pagina)
            chave = None
            if sistema == "projudi":
                refs = RE_REF_PROJUDI.findall(texto)
                if refs:
                    seq, item = refs[-1]
                    chave = None if item == "0" else f"{int(seq)}.{int(item)}"
                    if chave and chave not in rotulos and (arq := RE_ARQ_PROJUDI.findall(texto)):
                        rotulos[chave] = arq[-1].strip()
                    if not chave:       # página da movimentação (X.0): fecha o documento anterior
                        anterior, pendentes = None, []
                        continue
                elif RE_ERRO_PROJUDI.search(texto):
                    erros += 1
                    anterior, pendentes = None, []
                    continue
            else:
                rod = RE_RODAPE_EPROC.findall(texto)
                if rod:
                    evento, codigo = rod[-1]
                    chave = f"{int(evento)}, {codigo}"
            if not chave:
                pendentes.append((parte, indice, texto))
                continue
            d = docs.setdefault(chave, {"paginas": [], "textos": []})
            if anterior == chave:
                for p, i, t in pendentes:
                    d["paginas"].append((p, i))
                    d["textos"].append(t)
            pendentes = []
            d["paginas"].append((parte, indice))
            d["textos"].append(texto)
            anterior = chave
    for chave, d in docs.items():
        if sistema == "projudi":
            d["rotulo"] = rotulos.get(chave, "")
            d["tipo"] = d["rotulo"]
        else:
            evento, codigo = chave.split(", ", 1)
            numero = re.search(r"(\d+)$", codigo)
            d["rotulo"] = codigo
            d["tipo"] = tipos.get((int(evento), int(numero.group(1))) if numero else None, "")
    return {"documentos": docs, "paginas": total, "erros": erros, "leitores": leitores}


def _podar_recursos(pagina, leitor):
    """O PDF unificado do eproc dá a cada página a lista de imagens do arquivo inteiro. Sem a poda, cada
    documento separado carregaria o processo todo. Mantém só os XObjects que o conteúdo da página desenha."""
    try:
        recursos = pagina.get("/Resources")
        recursos = recursos.get_object() if recursos is not None else None
        objetos = recursos.get("/XObject") if recursos is not None else None
        objetos = objetos.get_object() if objetos is not None else None
        if not objetos or len(objetos) <= 1:
            return
        conteudo = pagina.get_contents()
        if conteudo is None:
            return
        usados = {str(operandos[0]) for operandos, operador in ContentStream(conteudo, leitor).operations
                  if operador == b"Do" and operandos}
        novo = DictionaryObject({NameObject(k): v for k, v in recursos.items() if k != "/XObject"})
        novo[NameObject("/XObject")] = DictionaryObject({NameObject(k): v for k, v in objetos.items() if k in usados})
        pagina[NameObject("/Resources")] = novo
    except Exception:  # noqa: BLE001 - na dúvida, copia a página como veio
        return


def _pdf_do_documento(leitores, paginas):
    escritor = PdfWriter()
    for parte, indice in paginas:
        pagina = leitores[parte].pages[indice]
        _podar_recursos(pagina, leitores[parte])
        escritor.add_page(pagina)
    saida = io.BytesIO()
    escritor.write(saida)
    return saida.getvalue()


def _seq(chave):
    return int(re.match(r"(\d+)", chave).group(1))


# ----------------------------------------------------------------- seleção
# Com os autos inteiros no servidor, escolhe o que vai na íntegra para a IA. O restante fica em documentos/,
# listado no pacote com o caminho do texto (o Claude pode abrir; o índice completo vai sempre).
RE_DECISORIO = re.compile(r"(senten|decis|despach|ato ordinat|julgad|homolog|extint|extin[çc][ãa]o|deferid|indeferid|"
                          r"acolhid|rejeitad|mero expediente|DESPADEC|ATOORD|SENT\d)", re.I)
PESQUISAS = [
    ("SISBAJUD", re.compile(r"sisbajud|bacenjud|minuta de bloqueio|comprovante de bloqueio", re.I)),
    ("RENAJUD", re.compile(r"renajud", re.I)),
    ("INFOJUD", re.compile(r"infojud", re.I)),
    ("PREVJUD/INSS", re.compile(r"prevjud|\binss\b|\bcnis\b", re.I)),
    ("SERPJUD/SREI", re.compile(r"serp\s*-?\s*jud|\bsrei\b", re.I)),
    ("SIEL", re.compile(r"\bsiel\b", re.I)),
    ("COPEL", re.compile(r"copel", re.I)),
    ("SANEPAR", re.compile(r"sanepar", re.I)),
    ("DETRAN", re.compile(r"detran", re.I)),
    ("SERASAJUD", re.compile(r"serasa", re.I)),
    ("CNIB", re.compile(r"\bcnib\b", re.I)),
]
DISPENSAVEL = re.compile(r"procura[çc]|substabelec|contrato social|documentos? pessoa|carta de preposi|"
                         r"comprovante de (resid|endere)|atos? constitutiv|estatuto|\bkit\b|\bPROC\d|CONTRSOCIAL", re.I)
INICIAL = re.compile(r"peti[çc][ãa]o inicial|\bINIC\d", re.I)
TITULO = re.compile(r"nota promiss|promiss[óo]ria|cheque|duplicata|confiss[ãa]o de d[íi]vida|t[íi]tulo|"
                    r"contrato(?! social)|compromisso de compra", re.I)
CALCULO = re.compile(r"c[áa]lculo|planilha|demonstrativo|\bCALC\d", re.I)
SENTENCA = re.compile(r"senten|ac[óo]rd[ãa]o|\bSENT\d|\bACOR\d", re.I)
DEFESA = re.compile(r"contesta|embargos|impugna|exce[çc][ãa]o|\bCONT\d|EMBARG", re.I)
TERMO_ACORDO = re.compile(r"acordo|termo de audi|concilia", re.I)
CITACAO = re.compile(r"\b(?:movs?\.|movimentos?|seq\.|sequenciais?|eventos?)\s*(?:n[º°o.]\s*)?(\d{1,4})"
                     r"(?:\.(\d{1,3})\b|\s*,\s*([A-Z][A-Z0-9_]*\d+)\b|\b)", re.I)
GENERICOS = {"ato ordinatorio", "termo de audiencia", "despacho/decisao", "peticao inicial", "comprovante intimacao",
             "cumprimento de diligencia", "resultado de busca de informacoes bacenjud", "minuta de bloqueio"}
MENCIONAVEIS = {"procuracao", "substabelecimento"}   # tipos de uma palavra que, citados no ato, indicam o documento
SEM_REFERENTE = re.compile(r"\s*(Refer(ente|\.)?\s+ao\s+evento|Cumprimento de intima[çc][ãa]o).*$", re.I)


def _sem_acento(texto):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")


def selecionar(documentos, eventos, max_docs=40, max_chars=200000, max_chars_doc=40000):
    """Devolve OrderedDict(id -> motivo) dos documentos que vão na íntegra, em ordem de prioridade.

    Prioridades: tudo desde o penúltimo ato decisório (o objeto da intimação costuma estar entre os dois atos),
    o resultado mais recente de cada pesquisa (SISBAJUD, RENAJUD, INFOJUD...), inicial, título e cálculo da
    inicial, sentença, termo do acordo homologado, defesa, cálculo mais recente, atos decisórios anteriores e os
    movimentos citados no texto dos atos escolhidos. Procurações, substabelecimentos e "kits" longos ficam em arquivo.
    """
    mapa = {d["id"]: d for d in documentos if d.get("id")}
    por_evento = OrderedDict()
    for d in documentos:
        if d.get("id"):
            por_evento.setdefault(d.get("evento") or 0, []).append(d)
    descricoes = {e.get("seq"): e.get("descricao") or "" for e in eventos or []}
    seqs = sorted(por_evento, reverse=True)

    def titulo(seq):
        return SEM_REFERENTE.sub("", descricoes.get(seq, ""))

    def rotulos(d):
        return f"{d.get('rotulo') or ''} {d.get('tipo') or ''}"

    def casa(rx, d):
        return bool(rx.search(rotulos(d)) or rx.search(titulo(d.get("evento"))))

    decisorios = [s for s in seqs if RE_DECISORIO.search(titulo(s) + " " + " ".join(rotulos(d) for d in por_evento[s]))]
    escolha = OrderedDict()

    def add(d, motivo, forcar=False):
        if d["id"] in escolha:
            return
        if not forcar and DISPENSAVEL.search(rotulos(d)) and (d.get("paginas") or 1) > 3:
            return
        escolha[d["id"]] = motivo

    ultimo = decisorios[0] if decisorios else None
    penultimo = decisorios[1] if len(decisorios) > 1 else None
    if ultimo is not None:
        for s in seqs:
            if s >= ultimo:
                for d in por_evento[s]:
                    add(d, "a partir do último ato decisório")
    else:
        for s in seqs[:5]:
            for d in por_evento[s]:
                add(d, "mais recentes")
    if penultimo is not None:
        for s in seqs:
            if penultimo <= s < ultimo:
                for d in por_evento[s]:
                    if not DISPENSAVEL.search(rotulos(d)):
                        add(d, "desde o penúltimo ato decisório")
    for nome, rx in PESQUISAS:
        for s in seqs:
            achados = [d for d in por_evento[s] if casa(rx, d)]
            if achados:
                for d in achados[:3]:
                    add(d, f"resultado mais recente ({nome})")
                break
    if seqs:
        primeiros = por_evento[seqs[-1]]
        for d in ([d for d in primeiros if INICIAL.search(rotulos(d))] or primeiros)[:1]:
            add(d, "petição inicial", forcar=True)
        for d in [d for d in primeiros if TITULO.search(rotulos(d)) and not DISPENSAVEL.search(rotulos(d))][:3]:
            add(d, "título ou documento da inicial")
        for d in [d for d in primeiros if CALCULO.search(rotulos(d))][:2]:
            add(d, "cálculo da inicial")

    def mais_recente(rx, motivo, limite=1, antes=None):
        for s in seqs:
            if antes is not None and s >= antes:
                continue
            achados = [d for d in por_evento[s] if casa(rx, d)]
            if achados:
                for d in achados[:limite]:
                    add(d, motivo)
                return s
        return None

    mais_recente(SENTENCA, "sentença ou acórdão")
    homologacao = next((s for s in seqs if re.search(r"homolog", titulo(s), re.I) and re.search(r"acordo", titulo(s), re.I)), None)
    if homologacao is not None:
        mais_recente(TERMO_ACORDO, "termo do acordo homologado", limite=2, antes=homologacao)
    mais_recente(DEFESA, "defesa da parte contrária")
    mais_recente(CALCULO, "cálculo mais recente")
    for s in decisorios[2:6]:
        for d in por_evento[s][:2]:
            add(d, "ato decisório anterior")
    # Movimentos citados no texto dos atos escolhidos: o documento exato ("mov. 194.2", "evento 1, CONTR4") ou,
    # quando só o movimento é citado, até 3 documentos dele (sem procurações e afins).
    atos = [mapa[i] for i in list(escolha) if RE_DECISORIO.search(rotulos(mapa[i]) + " " + titulo(mapa[i].get("evento")))]
    citados = []
    for d in atos:
        for m in CITACAO.finditer(d.get("texto") or ""):
            n, item, codigo = int(m.group(1)), m.group(2), m.group(3)
            chave = f"{n}.{int(item)}" if item else (f"{n}, {codigo.upper()}" if codigo else n)
            if chave not in citados and (chave in mapa or (n in por_evento and n != d.get("evento"))):
                citados.append(chave)
    for chave in citados[:12]:
        if isinstance(chave, str) and chave in mapa:
            add(mapa[chave], f"citado em ato do processo ({'mov.' if '.' in chave else 'evento'} {chave})", forcar=True)
        elif isinstance(chave, int):
            for d in [x for x in por_evento[chave] if not DISPENSAVEL.search(rotulos(x))][:3]:
                add(d, f"citado em ato do processo ({'mov.' if '.' in str(d['id']) else 'evento'} {chave})")
    # Documentos cujo tipo é mencionado nos dois últimos atos decisórios (ex.: "junte o contrato social atualizado").
    recentes = " ".join(_sem_acento(d.get("texto") or "") for d in atos
                        if d.get("evento") in (ultimo, penultimo))
    if recentes:
        por_tipo = OrderedDict()
        for d in sorted((x for x in documentos if x.get("id")), key=lambda x: -(x.get("evento") or 0)):
            tipo = re.sub(r"\s+", " ", _sem_acento((d.get("tipo") or d.get("rotulo") or "").strip()))
            especifico = (len(tipo.split()) >= 2 or tipo in MENCIONAVEIS) and tipo not in GENERICOS
            if especifico and re.search(rf"\b{re.escape(tipo)}\b", recentes):
                por_tipo.setdefault(tipo, []).append(d)
        for docs_tipo in por_tipo.values():
            for d in docs_tipo[:2]:
                add(d, "tipo mencionado no ato a cumprir", forcar=True)

    integra, total = OrderedDict(), 0
    for doc_id, motivo in escolha.items():
        if len(integra) >= max_docs:
            break
        custo = min(len(mapa[doc_id].get("texto") or ""), max_chars_doc) + 200
        if integra and total + custo > max_chars:
            continue
        integra[doc_id] = motivo
        total += custo
    return integra


def montar(sistema, base, arquivos):
    """Monta o pacote (formato de analise.salvar_pacote) a partir do índice lido no sistema e dos PDFs exportados.

    Devolve (pacote, faltantes): faltantes são os ids do índice que a exportação não trouxe, para a leitura
    documento a documento.
    """
    sep = separar(sistema, arquivos)
    exportados = sep["documentos"]
    if not exportados:
        raise ErroExportacao("O arquivo exportado não trouxe documentos reconhecíveis.")
    indice = OrderedDict((str(x.get("id")), x) for x in base.get("indice") or [] if x.get("id"))
    datas = {e.get("seq"): e.get("data") or "" for e in base.get("eventos") or []}
    documentos = []
    for chave, d in exportados.items():
        info = indice.get(chave) or {}
        seq = _seq(chave)
        bruto = "\n\n".join(d["textos"])
        texto, carimbos = limpar_texto(bruto)
        if carimbos:
            texto = (texto + "\n\n" + "\n".join(f"[{c}]" for c in carimbos[:3])).strip()
        npag = len(d["paginas"])
        documentos.append({
            "ref": f"mov. {chave}" if sistema == "projudi" else f"evento {chave}",
            "evento": seq, "id": chave,
            "rotulo": info.get("rotulo") or d["rotulo"] or chave,
            "tipo": d.get("tipo") or "",
            "data": datas.get(seq, ""),
            "pdf": _pdf_do_documento(sep["leitores"], d["paginas"]),
            "texto": texto, "paginas": npag, "sem_texto": sem_texto(bruto, npag),
            "origem": "exportação",
        })
    faltantes = [k for k in indice if k not in exportados]
    avisos = list(base.get("avisos") or [])
    if sep["erros"]:
        avisos.append(f"A exportação do tribunal trouxe {sep['erros']} página(s) com 'Erro ao adicionar documento' "
                      "(em geral, movimentos de expedição/confirmação de intimação).")
    pacote = {k: v for k, v in base.items() if k not in ("indice", "documentos", "nao_coletados")}
    pacote.update(documentos=documentos, avisos=avisos, origem="exportacao",
                  exportacao={"arquivos": len(arquivos), "paginas": sep["paginas"], "documentos": len(documentos),
                              "faltantes": list(faltantes)})
    return pacote, faltantes
