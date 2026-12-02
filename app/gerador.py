"""Geração do PDF/DOCX com o timbrado (gerar_peticao.py) e do demonstrativo de cálculo."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from . import calculo, horario
from .config import GERADOR, MOTOR, SAIDA, TIMBRADO

MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
         "novembro", "dezembro"]
FECHO_MANUAL = re.compile(
    r"^\s*(termos em que|nestes termos|pede deferimento|cascavel\s*[,/-]|\*{0,2}[ée]rico henrique|\*{0,2}vinicius luconi|"
    r"\*{0,2}oab/pr|\d{1,2} de [a-zç]+ de \d{4}\.?$)", re.I)
MARCADOR = re.compile(r"\{\{\s*([A-Z_]+)\s*\}\}")
_TRAVA_NOMES = threading.Lock()


def data_extenso(d=None):
    d = d or horario.hoje()
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def limpar_nome(s, maximo=150):
    s = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", str(s or "")).strip(" .")
    return re.sub(r"\s+", " ", s)[:maximo].strip() or "Documento"


def nome_unico(pasta: Path, base, extensoes):
    nome, n = base, 2
    while any((pasta / f"{nome}{e}").exists() for e in extensoes):
        nome = f"{base} ({n})"
        n += 1
    return nome


def pasta_do_dia(sub=None):
    p = SAIDA / horario.hoje().isoformat()
    if sub:
        p = p / sub
    p.mkdir(parents=True, exist_ok=True)
    return p


def normalizar_peca(peca):
    peca = re.sub(r"^```[a-z]*\s*|\s*```$", "", (peca or "").strip())
    linhas = peca.splitlines()
    while linhas and (not linhas[-1].strip() or FECHO_MANUAL.match(linhas[-1])):
        linhas.pop()
    texto = "\n".join(linhas)
    if not re.search(r"^@DATA\s*:", texto, re.M):
        texto += f"\n@DATA: {data_extenso()}"
    return texto + "\n"


def montar_texto(peca, resultado_calculo=None, demonstrativo_no_fim=True):
    """Peça normalizada, com os marcadores do cálculo substituídos e o demonstrativo ao final."""
    texto = normalizar_peca(peca)
    if resultado_calculo:
        ph = calculo.placeholders(resultado_calculo)
        texto = MARCADOR.sub(lambda m: ph.get(m.group(1), m.group(0)), texto)
        if demonstrativo_no_fim:
            texto += calculo.markup(resultado_calculo, anexo=True)
    return texto


def marcadores_restantes(texto):
    return sorted(set(MARCADOR.findall(texto)))


def _soffice_windows():
    """Pastas do LibreOffice no Windows. soffice.com é a versão de console: ela só
    termina quando a conversão acaba, enquanto soffice.exe devolve o controle na hora."""
    if os.name != "nt":
        return []
    raizes = [os.environ.get(v) for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
    return [str(Path(r) / "LibreOffice" / "program" / nome)
            for nome in ("soffice.com", "soffice.exe") for r in raizes if r]


def soffice():
    for c in (os.environ.get("SOFFICE"), shutil.which("soffice.com"), shutil.which("soffice"),
              shutil.which("libreoffice"), *_soffice_windows(),
              "/usr/bin/soffice", "/usr/lib/libreoffice/program/soffice", "/opt/libreoffice/program/soffice"):
        if c and Path(c).exists():
            return c
    return None


def gerar(txt: Path, destino_sem_ext: Path, sem_timbrado=False):
    """Roda o gerador do escritório. Devolve (código, stdout, stderr); código 2 = peça bloqueada.
    sem_timbrado: sem o cabeçalho e o rodapé do timbrado (o demonstrativo de cálculo)."""
    env = os.environ.copy()
    so = soffice()
    if so:
        env["SOFFICE"] = so
    args = [sys.executable, str(GERADOR), str(txt), "--saida", str(destino_sem_ext), "--timbrado", str(TIMBRADO)]
    if sem_timbrado:
        args.append("--sem-timbrado")
    if not so:
        args.append("--sem-pdf")
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
                       cwd=str(MOTOR), timeout=600)
    return p.returncode, p.stdout or "", p.stderr or ""


def arquivos_gerados(destino_sem_ext: Path, tipo_base="peca"):
    out = []
    for ext, rotulo in ((".pdf", "PDF"), (".docx", "DOCX")):
        f = Path(f"{destino_sem_ext}{ext}")      # o nome tem pontos (nº CNJ): não usar with_suffix
        if f.exists():
            out.append({"tipo": f"{tipo_base}_{ext[1:]}", "rotulo": rotulo, "nome": f.name,
                        "caminho": f.relative_to(SAIDA).as_posix()})
    return out


def gerar_demonstrativo(resultado_calculo, nome_base, pasta_trabalho: Path):
    """Demonstrativo em arquivo próprio (com local, data e assinaturas, sem 'Termos em que'), sem o cabeçalho e o
    rodapé do timbrado."""
    pasta = pasta_do_dia("Cálculos")
    pasta_trabalho.mkdir(parents=True, exist_ok=True)
    with _TRAVA_NOMES:
        # Reserva o nome de saída e usa um .txt próprio: dois demonstrativos ao mesmo tempo não se misturam.
        nome = nome_unico(pasta, limpar_nome(nome_base), [".pdf", ".docx"])
        (pasta / f"{nome}.docx").touch()
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", prefix="demonstrativo-", dir=pasta_trabalho,
                                     delete=False) as arq:
        arq.write(calculo.markup(resultado_calculo, anexo=False) + f"@DATA: {data_extenso()}\n")
    txt = Path(arq.name)
    try:
        codigo, out, err = gerar(txt, pasta / nome, sem_timbrado=True)
    finally:
        txt.unlink(missing_ok=True)
    if codigo != 0:
        reserva = pasta / f"{nome}.docx"
        if reserva.exists() and not reserva.stat().st_size:
            reserva.unlink()
        print(f"Demonstrativo recusado pelo gerador: {(err or out).strip()[-400:]}", flush=True)
        raise RuntimeError("Não foi possível montar o demonstrativo em PDF/DOCX. Confira os valores e tente de novo.")
    return arquivos_gerados(pasta / nome, "calculo")


def relatorio_md(numero, sistema_nome, res, arquivos, calc=None, versao=1, adendo=""):
    prazo = res.get("prazo") or {}
    sit = "Peça gerada" if any(a["tipo"].startswith("peca_") for a in arquivos) else "Sem peça"
    if sit == "Sem peça" and res.get("depende_do_cliente"):
        sit += " · **Depende do cliente**"

    def lista(itens):
        itens = [str(i) for i in (itens or []) if str(i).strip()]
        return "\n".join(f"- {i}" for i in itens) if itens else "- (nenhum)"

    blocos = [f"# {numero} · {sistema_nome}", "",
              f"**Situação:** {sit} · versão {versao}", ""]
    if adendo:
        blocos += [f"**Ajuste pedido nesta versão:** {adendo}", ""]
    blocos += ["## Ficha do processo",
               f"- Cliente: {res.get('cliente', '')} ({res.get('polo_cliente', '')})",
               f"- Parte contrária: {res.get('parte_contraria', '')}",
               f"- Fase: {res.get('fase', '')}", "",
               "## O que está pendente", res.get("ato_pendente", ""), "",
               "## Providência", f"**{res.get('providencia', '')}**. {res.get('justificativa', '')}"]
    if res.get("modelo_utilizado"):
        blocos.append(f"Modelo utilizado: {res['modelo_utilizado']}")
    if res.get("motivo_sem_peca"):
        blocos.append(f"**Por que não há peça:** {res['motivo_sem_peca']}")
    blocos += ["", "## Prazo (confirme no sistema)",
               f"- Base legal: {prazo.get('base_legal', '')}",
               f"- Contagem: {prazo.get('contagem', '')}",
               f"- Termo final estimado: {prazo.get('termo_final_estimado', '')}",
               f"- Observação: {prazo.get('observacao', '')}", ""]
    if calc:
        blocos += ["## Cálculo", f"- Total atualizado até {calculo.fmt_data(calc['parametros']['data_calculo'])}: "
                   f"**{calculo.fmt_moeda(calc['total'])}**"]
        blocos += [f"- {f}" for f in calculo.criterios_texto(calc)]
        fontes = (res.get("calculo") or {}).get("fontes") or []
        if fontes:
            blocos += ["- Fontes dos dados:"] + [f"  - {f}" for f in fontes]
        if calc.get("avisos"):
            blocos += ["- Avisos do cálculo:"] + [f"  - {a}" for a in calc["avisos"]]
        blocos.append("")
    blocos += ["## Documentos a anexar", lista(res.get("documentos_anexar")), "",
               "## Riscos", lista(res.get("riscos")), "",
               "## Observações", lista(res.get("observacoes")), ""]
    if (res.get("mensagem_cliente") or "").strip():
        blocos += ["## Mensagem para o cliente", res["mensagem_cliente"].strip(), ""]
    blocos += ["## Arquivos", lista([a["nome"] for a in arquivos if a["tipo"] != "relatorio"])]
    return "\n".join(blocos) + "\n"
