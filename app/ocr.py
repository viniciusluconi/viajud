"""OCR dos documentos escaneados, com o tesseract em português.

Uma página é "escaneada" quando, tirado o carimbo que o tribunal imprime em todas as páginas, não sobra texto. Só
essas páginas passam pelo OCR (200 dpi, tons de cinza), em paralelo, dos documentos mais recentes para os mais
antigos, até o limite de páginas por coleta. O texto lido entra no arquivo .txt do documento, identificado como OCR.
"""
import os
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pypdf import PdfReader

from . import exportacao

DPI = 200
TRABALHADORES = max(1, min(3, (os.cpu_count() or 2) - 1))     # deixa uma CPU para o app e o navegador
LIMITE_PAGINA_S = 120
CABECALHO = "[Texto obtido por OCR ({paginas}): pode conter erros de leitura; o original está no PDF.]"


def disponivel():
    return bool(shutil.which("tesseract") and shutil.which("pdftoppm"))


def _tem_imagem(objeto, profundidade=0):
    """A página (ou formulário) desenha alguma imagem? Sem imagem não há o que ler: o texto já foi extraído."""
    try:
        recursos = objeto.get("/Resources")
        recursos = recursos.get_object() if recursos is not None else {}
        objetos = recursos.get("/XObject")
        for ref in (objetos.get_object() if objetos is not None else {}).values():
            x = ref.get_object()
            if x.get("/Subtype") == "/Image":
                return True
            if x.get("/Subtype") == "/Form" and profundidade < 3 and _tem_imagem(x, profundidade + 1):
                return True
        conteudo = objeto.get_contents() if hasattr(objeto, "get_contents") else objeto
        dados = conteudo.get_data() if conteudo is not None else b""
        return bool(re.search(rb"(^|\s)BI\s", dados))          # imagem embutida no conteúdo
    except Exception:  # noqa: BLE001 - na dúvida, tenta o OCR
        return True


def paginas_sem_texto(pdf):
    """Números (a partir de 1) das páginas com imagem e sem texto aproveitável além do carimbo do tribunal."""
    try:
        paginas = PdfReader(str(pdf)).pages
        total = len(paginas)
    except Exception:  # noqa: BLE001
        return []
    saida = []
    for numero in range(1, total + 1):
        try:
            texto = paginas[numero - 1].extract_text() or ""
        except Exception:  # noqa: BLE001
            texto = ""
        util, _ = exportacao.limpar_texto(texto)
        if len(re.sub(r"\s+", "", util)) < 30 and _tem_imagem(paginas[numero - 1]):
            saida.append(numero)
    return saida


def ler_pagina(pdf, numero, pasta_tmp, chave="0"):
    """Renderiza a página e devolve o texto lido pelo tesseract ("" se falhar)."""
    base = Path(pasta_tmp) / f"pagina-{chave}-{numero}"
    imagem = base.with_suffix(".png")
    try:
        r = subprocess.run(["pdftoppm", "-r", str(DPI), "-gray", "-png", "-f", str(numero), "-l", str(numero),
                            "-singlefile", str(pdf), str(base)], capture_output=True, timeout=LIMITE_PAGINA_S)
        if r.returncode or not imagem.exists():
            return ""
        r = subprocess.run(["tesseract", str(imagem), "stdout", "-l", "por"], capture_output=True,
                           timeout=LIMITE_PAGINA_S, env={**os.environ, "OMP_THREAD_LIMIT": "1"})
        return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""
    finally:
        imagem.unlink(missing_ok=True)


def _faixas(numeros):
    partes, ini = [], None
    for i, n in enumerate(numeros):
        if ini is None:
            ini = n
        if i + 1 == len(numeros) or numeros[i + 1] != n + 1:
            partes.append(str(ini) if ini == n else f"{ini} a {n}")
            ini = None
    return ("página " if len(numeros) == 1 else "páginas ") + ", ".join(partes)


def aplicar(itens, pasta_docs, max_paginas, progresso=None, cancelado=None):
    """itens: [(metadados, texto)] dos documentos já gravados em pasta_docs. Faz o OCR das páginas escaneadas e
    devolve (textos atualizados na mesma ordem, avisos). Atualiza nos metadados: ocr, paginas_ocr, sem_texto e
    caracteres, e reescreve o .txt de cada documento lido."""
    textos = [t for _, t in itens]
    if max_paginas <= 0 or not disponivel():
        return textos, []
    candidatos = []
    for i, (meta, _texto) in enumerate(itens):
        if not meta.get("arquivo"):
            continue
        paginas = meta.get("paginas") or 1
        # inteiramente escaneado, ou com pouco texto por página (pode misturar páginas digitadas e escaneadas)
        if meta.get("sem_texto") or (paginas >= 2 and (meta.get("caracteres") or 0) / paginas < 400):
            candidatos.append(i)
    candidatos.sort(key=lambda i: -(itens[i][0].get("evento") or 0))
    tarefas, restante, cortados = [], max_paginas, 0
    for i in candidatos:
        pdf = Path(pasta_docs) / itens[i][0]["arquivo"]
        paginas = paginas_sem_texto(pdf)
        if not paginas:
            continue
        if restante <= 0:
            cortados += 1
            continue
        if len(paginas) > restante:
            cortados += 1
        paginas = paginas[:restante]
        restante -= len(paginas)
        tarefas += [(i, pdf, n) for n in paginas]
    avisos = [f"OCR limitado a {max_paginas} página(s) por coleta: {cortados} documento(s) escaneado(s) ficaram "
              "sem leitura completa."] if cortados else []
    if not tarefas:
        return textos, avisos
    if progresso:
        progresso(f"Lendo documentos escaneados (OCR): {len(tarefas)} página(s)…")
    with tempfile.TemporaryDirectory(prefix="fl-ocr-") as tmp, ThreadPoolExecutor(TRABALHADORES) as pool:
        # Cancelada a coleta, as páginas que faltam são puladas (o OCR leva ~1 s por página).
        lidos = list(pool.map(lambda t: "" if cancelado and cancelado() else ler_pagina(t[1], t[2], tmp, chave=str(t[0])),
                              tarefas))
    por_doc = {}
    for (i, _pdf, numero), texto in zip(tarefas, lidos):
        util, _ = exportacao.limpar_texto(texto)
        por_doc.setdefault(i, []).append((numero, util.strip()))
    for i, paginas in por_doc.items():
        meta, anterior = itens[i]
        lidas = [n for n, t in paginas if len(re.sub(r"\s+", "", t)) >= 20]
        if not lidas:
            continue
        corpo = "\n\n".join(t for n, t in paginas if n in lidas)
        bloco = CABECALHO.format(paginas=_faixas(lidas)) + "\n" + corpo
        texto = (bloco + ("\n\n" + anterior.strip() if anterior.strip() else "")) if meta.get("sem_texto") \
            else (anterior.rstrip() + "\n\n" + bloco)
        meta.update(ocr=True, paginas_ocr=lidas, caracteres=len(texto),
                    sem_texto=exportacao.sem_texto(corpo, len(lidas)) if meta.get("sem_texto") else False)
        (Path(pasta_docs) / meta["txt"]).write_text(texto, encoding="utf-8")
        textos[i] = texto
    return textos, avisos
