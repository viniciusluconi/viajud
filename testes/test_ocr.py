"""OCR dos documentos escaneados: página só com imagem e o carimbo do tribunal, documento misto, limite de páginas
por coleta (mais recentes primeiro), OCR desligado e envio da imagem do documento lido por OCR à IA."""
import base64
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_exportacao import _texto, montar_pdf, rodape_pj  # noqa: E402

CERTIDAO = ["CERTIDAO DO OFICIAL DE JUSTICA", "Certifico que o Executado mudou-se para a",
            "Rua das Palmeiras, 123, em Cascavel."]


def pdf_escaneado(linhas, rodape, pasta, nome, texto_digitado=None):
    """PDF com a página em imagem (como um escaneado) e só o carimbo do tribunal como texto. texto_digitado, se
    dado, vira uma primeira página com texto normal (documento misto)."""
    grande = PdfWriter()
    fonte = grande._add_object(DictionaryObject({
        NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"), NameObject("/Encoding"): NameObject("/WinAnsiEncoding")}))
    pagina = grande.add_blank_page(width=595, height=842)
    fluxo = DecodedStreamObject()
    fluxo.set_data(_texto(linhas).replace(b"/F1 9 Tf", b"/F1 16 Tf").replace(b"11 TL", b"22 TL"))
    pagina[NameObject("/Contents")] = grande._add_object(fluxo)
    pagina[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): fonte})})
    origem = Path(pasta) / f"{nome}-texto.pdf"
    with origem.open("wb") as f:
        grande.write(f)
    subprocess.run(["pdftoppm", "-r", "150", "-gray", "-f", "1", "-l", "1", "-singlefile", str(origem),
                    str(Path(pasta) / nome)], check=True)
    dados = (Path(pasta) / f"{nome}.pgm").read_bytes()
    magica, largura, altura, _maximo = dados.split(maxsplit=4)[:4]
    assert magica == b"P5"
    pixels = dados[-int(largura) * int(altura):]
    w = PdfWriter()
    if texto_digitado:
        w.append(PdfReader(__import__("io").BytesIO(montar_pdf([(texto_digitado, rodape)]))))
    fonte = w._add_object(DictionaryObject({
        NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"), NameObject("/Encoding"): NameObject("/WinAnsiEncoding")}))
    imagem = DecodedStreamObject()
    imagem.set_data(pixels)
    imagem.update({NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Image"),
                   NameObject("/Width"): NumberObject(int(largura)), NameObject("/Height"): NumberObject(int(altura)),
                   NameObject("/ColorSpace"): NameObject("/DeviceGray"), NameObject("/BitsPerComponent"): NumberObject(8)})
    imagem = imagem.flate_encode()
    pagina = w.add_blank_page(width=595, height=842)
    conteudo = DecodedStreamObject()
    conteudo.set_data(b"q 595 0 0 842 0 0 cm /Im1 Do Q\n" + _texto(rodape, y=30))
    pagina[NameObject("/Contents")] = w._add_object(conteudo)
    pagina[NameObject("/Resources")] = DictionaryObject({
        NameObject("/XObject"): DictionaryObject({NameObject("/Im1"): w._add_object(imagem)}),
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): fonte})})
    saida = __import__("io").BytesIO()
    w.write(saida)
    return saida.getvalue()


def documento(pdf, evento, rotulo):
    return {"b64": base64.b64encode(pdf).decode(), "ref": f"mov. {evento}.1", "id": f"{evento}.1", "evento": evento,
            "rotulo": rotulo, "data": "10/11/2026", "motivo": "teste"}


def main_teste():
    if not (shutil.which("tesseract") and shutil.which("pdftoppm")):
        print("tesseract ou pdftoppm ausente: teste do OCR não executado.")
        return
    with TemporaryDirectory() as dados:
        os.environ["VIAJUD_DADOS"] = dados
        from app import analise, db, openai_ia
        db.iniciar()
        escaneado = pdf_escaneado(CERTIDAO, rodape_pj("4.1", "JUNTADA DE CERTIDÃO", "Certidão"), dados, "certidao")
        assert analise.ler_pdf(escaneado)[1] == 1
        misto = pdf_escaneado(["AVISO DE RECEBIMENTO", "Motivo da devolucao: mudou-se"],
                              rodape_pj("2.1", "JUNTADA DE AR", "Citação"), dados, "misto",
                              texto_digitado=["Carta de citação expedida ao Executado no endereço informado na petição",
                                              "inicial, com aviso de recebimento, conforme a decisão anterior."])
        normal = montar_pdf([(["DECISÃO - Intime-se o Exequente sobre a certidão do oficial de justiça do mov. 4.1."],
                              rodape_pj("5.1", "OUTRAS DECISÕES", "Decisão"))])

        def salvar(nome, docs):
            pasta = Path(dados) / "trabalho" / nome
            pacote = {"sistema": "projudi", "numero": "0000001-00.2026.8.16.0021", "eventos": [], "avisos": [],
                      "documentos": docs}
            return analise.salvar_pacote(pacote, pasta), pasta

        db.cfg_gravar("ocr_ativo", "1")
        db.cfg_gravar("ocr_max_paginas", "300")
        mensagens = []
        salvo, pasta = analise.salvar_pacote(
            {"sistema": "projudi", "numero": "0000001-00.2026.8.16.0021", "eventos": [], "avisos": [],
             "documentos": [documento(normal, 5, "Decisão"), documento(escaneado, 4, "Certidão"),
                            documento(misto, 2, "Citação")]},
            Path(dados) / "trabalho" / "completo", progresso=mensagens.append), Path(dados) / "trabalho" / "completo"
        docs = {d["id"]: d for d in salvo["documentos"]}
        assert docs["4.1"]["ocr"] and docs["4.1"]["paginas_ocr"] == [1] and not docs["4.1"]["sem_texto"], docs["4.1"]
        texto = (pasta / "documentos" / docs["4.1"]["txt"]).read_text(encoding="utf-8")
        assert texto.startswith("[Texto obtido por OCR (página 1)") and "mudou-se" in texto.lower(), texto
        assert "Palmeiras" in texto and "Assinado digitalmente por Fulano Juiz" in texto      # carimbo continua no fim
        assert docs["2.1"]["ocr"] and docs["2.1"]["paginas_ocr"] == [2], docs["2.1"]           # misto: só a página 2
        misto_txt = (pasta / "documentos" / docs["2.1"]["txt"]).read_text(encoding="utf-8")
        assert misto_txt.index("Carta de citação") < misto_txt.index("[Texto obtido por OCR (página 2)")
        assert "devolu" in misto_txt.lower()
        assert "ocr" not in docs["5.1"] and any("OCR" in m for m in mensagens)
        md = (pasta / "pacote.md").read_text(encoding="utf-8")
        assert "texto de página escaneada obtido por OCR" in md and "Palmeiras" in md
        (pasta / "tarefa.md").write_text("Tarefa de teste.", encoding="utf-8")
        _, _, pdfs = openai_ia._contexto(pasta, None, None)
        assert {p.name for p in pdfs} == {docs["4.1"]["arquivo"], docs["2.1"]["arquivo"]}    # imagem confirma marcas

        db.cfg_gravar("ocr_max_paginas", "1")          # limite: só o documento mais recente
        salvo, _ = salvar("limite", [documento(escaneado, 2, "Certidão antiga"), documento(escaneado, 7, "Certidão nova")])
        docs = {d["id"]: d for d in salvo["documentos"]}
        assert docs["7.1"].get("ocr") and not docs["2.1"].get("ocr") and docs["2.1"]["sem_texto"]
        assert any("OCR limitado a 1 página" in a for a in salvo["avisos"])

        db.cfg_gravar("ocr_ativo", "0")
        salvo, _ = salvar("desligado", [documento(escaneado, 4, "Certidão")])
        assert salvo["documentos"][0]["sem_texto"] and not salvo["documentos"][0].get("ocr")
    print("OCR: escaneado, misto, limite por coleta, desligado e envio à IA verificados.")


if __name__ == "__main__":
    main_teste()
