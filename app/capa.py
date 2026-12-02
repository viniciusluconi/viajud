"""Classe e juízo do processo, para a lista e a página do processo.

A lista do eproc traz só o código do juízo ("CAS17VJ01", com o "Cadastrar Lembrete" da célula grudado) e a classe em
maiúsculas; a do Projudi, o nome da vara e nenhuma classe. A capa coletada com os autos traz os dois por extenso
(eproc: "Classe da ação" e "Órgão Julgador"; Projudi: "Classe Processual" e "Vara"). Ela fica em `dados.capa` do
processo, e o nome de cada juízo do eproc fica num mapa código → nome, que vale também para os processos ainda não
coletados do mesmo juízo.

Os dados das intimações não mudam (entram na assinatura): a limpeza é só na exibição.
"""
import json
import re
import threading
from pathlib import Path

from . import db
from .config import eh_eproc

CFG_MAPA = "juizos_eproc"
RE_CLASSE = re.compile(r"(?mi)^[ \t]*Classe(?:[ \t]+da[ \t]+a[cç][aã]o|[ \t]+Processual)?[ \t]*:[ \t]*\n?[ \t]*([^\n]+)")
RE_JUIZO = re.compile(r"(?mi)^[ \t]*(?:[ÓO]rg[aã]o[ \t]+Julgador|Vara|Ju[ií]zo)[ \t]*:[ \t]*\n?[ \t]*([^\n]+)")
_trava = threading.Lock()
_mapa = None


def codigo_juizo(texto):
    """O código do juízo da lista do eproc, sem o link "Cadastrar Lembrete" que vem grudado."""
    return re.sub(r"\s*Cadastrar(?:\s*Lembrete)?\s*$", "", str(texto or ""), flags=re.I).strip()


def da_cabecalho(texto):
    texto = str(texto or "")
    classe = RE_CLASSE.search(texto)
    juizo = RE_JUIZO.search(texto)
    out = {}
    if classe:
        # Projudi: "12154 - Execução de Título Extrajudicial"; eproc: a classe pura.
        out["classe"] = re.sub(r"^\d+\s*-\s*", "", classe[1]).strip()[:200]
    if juizo:
        out["juizo"] = juizo[1].strip()[:200]
    return out


def _carregar_mapa():
    global _mapa
    if _mapa is None:
        _mapa = db.json_carregar(db.cfg_ler(CFG_MAPA, "{}"), {}) or {}
    return _mapa


def nome_do_juizo(sistema, codigo):
    with _trava:
        return _carregar_mapa().get(f"{sistema}|{codigo}") if codigo else None


def _registrar(sistema, intimacoes, capa):
    """Guarda o nome do juízo do eproc pelo código, quando todas as intimações do processo são do mesmo juízo."""
    if not eh_eproc(sistema) or not capa.get("juizo"):
        return
    codigos = {codigo_juizo(i.get("juizo")) for i in intimacoes or [] if isinstance(i, dict)}
    codigos.discard("")
    if len(codigos) != 1:
        return
    chave = f"{sistema}|{codigos.pop()}"
    with _trava:
        mapa = _carregar_mapa()
        if mapa.get(chave) != capa["juizo"]:
            mapa[chave] = capa["juizo"]
            db.cfg_gravar(CFG_MAPA, db.json_texto(mapa))


def gravar(pid, sistema, pacote):
    """Depois da coleta: a capa vai para `dados.capa` do processo e o juízo do eproc, para o mapa."""
    capa = da_cabecalho((pacote or {}).get("cabecalho"))
    db.executar("UPDATE processos SET dados=json_set(COALESCE(dados,'{}'),'$.capa',json(?)) WHERE id=?",
                (db.json_texto(capa), pid))
    _registrar(sistema, (pacote or {}).get("intimacoes"), capa)


def preencher_existentes():
    """Uma vez por processo já coletado antes desta versão: lê a capa do pacote guardado (fica {} sem pacote)."""
    for r in db.todos("SELECT id, sistema, pasta, dados FROM processos WHERE pasta IS NOT NULL "
                      "AND json_type(COALESCE(dados,'{}'),'$.capa') IS NULL"):
        arquivo = Path(r["pasta"]) / "pacote.json"
        try:
            pacote = json.loads(arquivo.read_text(encoding="utf-8")) if arquivo.is_file() else {}
        except (OSError, ValueError):
            pacote = {}
        intimacoes = (db.json_carregar(r["dados"], {}) or {}).get("intimacoes")
        gravar(r["id"], r["sistema"], {"cabecalho": pacote.get("cabecalho"), "intimacoes": intimacoes})


def exibicao(sistema, dados):
    """Classe, juízo e a parte (Projudi) para mostrar; textos crus, a formatação fica na tela."""
    dados = dados if isinstance(dados, dict) else {}
    capa = dados.get("capa") if isinstance(dados.get("capa"), dict) else {}
    atos = [a for a in dados.get("intimacoes") or [] if isinstance(a, dict)]
    primeiro = atos[0] if atos else {}
    if eh_eproc(sistema):
        codigo = codigo_juizo(primeiro.get("juizo"))
        return {"classe": capa.get("classe") or primeiro.get("classe") or "",
                "juizo": capa.get("juizo") or nome_do_juizo(sistema, codigo) or codigo, "parte": ""}
    linhas = primeiro.get("linhas") or []
    return {"classe": capa.get("classe") or "", "juizo": capa.get("juizo") or (linhas[1] if len(linhas) > 1 else ""),
            "parte": (linhas[0] if linhas else "") or primeiro.get("parte_juizo") or ""}
