"""Índices oficiais, atualizados automaticamente (BCB/SGS e IBGE/SIDRA).

- IPCA-15 (IBGE): SGS 7478; se o SGS falhar, SIDRA tabela 3065, variável 355.
- IPCA (SGS 433) e INPC (SGS 188): opções de correção quando o título fixar outro índice.
- Selic mensal: acumulação das taxas diárias (SGS 11), com todas as casas; meses sem dado diário: SGS 4390.
  O mês corrente (incompleto) não é gravado.
- Taxa legal: série oficial do BCB (SGS 29543, Res. CMN 5.171/2024, art. 8º). Mês ainda não divulgado:
  calculado pela fórmula do art. 2º, TL = max[(1 + Selic(m-1)) / (1 + IPCA-15(m-1)) - 1; 0], seis casas.
"""
import json
import threading
import time
import traceback
import urllib.request
from datetime import date

from . import db, horario

SGS_PRECOS = {"ipca15": 7478, "ipca": 433, "inpc": 188}
SGS_SELIC_DIARIA = 11
SGS_SELIC_MENSAL = 4390
SGS_TAXA_LEGAL = 29543
SIDRA_IPCA15 = "https://apisidra.ibge.gov.br/values/t/3065/n1/all/v/355/p/all"
NOMES = {
    "ipca15": "IPCA-15 (IBGE)",
    "ipca": "IPCA (IBGE)",
    "inpc": "INPC (IBGE)",
    "selic": "Selic mensal",
    "taxa_legal": "Taxa legal (BCB)",
}
INICIO_PRECOS = date(1994, 7, 1)
INICIO_SELIC = date(2002, 12, 1)
PRIMEIRA_TL = "2024-08"
_TRAVA = threading.Lock()


def _json(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "Scijud/2.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _num(v):
    return float(str(v).strip().replace(",", "."))


def _sgs_bruto(codigo, inicio, fim=None):
    """Lista [(date, valor)] do SGS, em janelas de até 10 anos (limite do serviço)."""
    fim = fim or horario.hoje()
    out = []
    a = inicio
    while a <= fim:
        b = min(date(a.year + 9, 12, 31), fim)
        url = (f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados?formato=json"
               f"&dataInicial={a:%d/%m/%Y}&dataFinal={b:%d/%m/%Y}")
        for item in _json(url):
            d, m, y = item["data"].split("/")
            out.append((date(int(y), int(m), int(d)), _num(item["valor"])))
        a = date(b.year + 1, 1, 1)
    return out


def _comp(d):
    return f"{d.year:04d}-{d.month:02d}"


def baixar_mensal(codigo, inicio):
    return {_comp(d): v for d, v in _sgs_bruto(codigo, inicio)}


def baixar_selic():
    """Selic acumulada no mês a partir das taxas diárias; o mês corrente fica de fora."""
    atual = _comp(horario.hoje())
    fatores = {}
    for d, v in _sgs_bruto(SGS_SELIC_DIARIA, INICIO_SELIC):
        c = _comp(d)
        fatores[c] = fatores.get(c, 1.0) * (1 + v / 100)
    pts = {c: round((f - 1) * 100, 8) for c, f in fatores.items() if c < atual}
    return pts


def baixar_sidra_ipca15():
    pontos = {}
    for linha in _json(SIDRA_IPCA15)[1:]:
        per, v = str(linha.get("D3C", "")), linha.get("V")
        if len(per) == 6 and v not in (None, "", "-", "...", "X"):
            try:
                pontos[f"{per[:4]}-{per[4:]}"] = _num(v)
            except ValueError:
                pass
    return pontos


def gravar(serie, pontos, fonte):
    if not pontos:
        return
    with db.conexao() as con:
        con.executemany(
            "INSERT INTO indices(serie, competencia, valor, fonte) VALUES(?,?,?,?) "
            "ON CONFLICT(serie, competencia) DO UPDATE SET valor=excluded.valor, fonte=excluded.fonte",
            [(serie, c, v, fonte) for c, v in pontos.items()])


def serie(nome):
    return {r["competencia"]: r["valor"] for r in db.todos(
        "SELECT competencia, valor FROM indices WHERE serie=? ORDER BY competencia", (nome,))}


def _anterior(c):
    y, m = int(c[:4]), int(c[5:])
    y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return f"{y:04d}-{m:02d}"


def _seguinte(c):
    y, m = int(c[:4]), int(c[5:])
    y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return f"{y:04d}-{m:02d}"


def taxa_legal_formula(selic_ant, ipca15_ant):
    """Art. 2º da Res. CMN 5.171/2024 (valores em % a.m.); resultado com seis casas decimais."""
    return round(max((1 + selic_ant / 100) / (1 + ipca15_ant / 100) - 1, 0) * 100, 6)


def completar_taxa_legal():
    """Calcula pela fórmula apenas os meses que o BCB ainda não divulgou."""
    selic, ipca15 = serie("selic"), serie("ipca15")
    oficiais = {r["competencia"] for r in db.todos(
        "SELECT competencia FROM indices WHERE serie='taxa_legal' AND fonte LIKE 'BCB/SGS%'")}
    atual = _comp(horario.hoje())
    pontos, c = {}, PRIMEIRA_TL
    while c <= atual:
        ant = _anterior(c)
        if c not in oficiais and ant in selic and ant in ipca15:
            pontos[c] = taxa_legal_formula(selic[ant], ipca15[ant])
        c = _seguinte(c)
    gravar("taxa_legal", pontos, "Calculada (Res. CMN 5.171/2024, art. 2º)")
    return len(pontos)


def atualizar():
    """Atualiza todas as séries. Devolve um resumo por série."""
    if not _TRAVA.acquire(blocking=False):
        return {"ok": False, "erro": "Atualização já em andamento."}
    resumo = {}

    def registra(nome, pts, fonte):
        gravar(nome, pts, fonte)
        resumo[nome] = {"ok": True, "meses": len(pts), "ultimo": max(pts) if pts else None, "fonte": fonte}

    try:
        for nome, codigo in SGS_PRECOS.items():
            try:
                registra(nome, baixar_mensal(codigo, INICIO_PRECOS), f"BCB/SGS {codigo}")
            except Exception as e:
                if nome == "ipca15":
                    try:
                        registra(nome, baixar_sidra_ipca15(), "IBGE/SIDRA 3065")
                        continue
                    except Exception:
                        pass
                resumo[nome] = {"ok": False, "erro": str(e)[:200]}
        try:
            atual = _comp(horario.hoje())
            mensal = {c: v for c, v in baixar_mensal(SGS_SELIC_MENSAL, INICIO_SELIC).items() if c < atual}
            gravar("selic", mensal, f"BCB/SGS {SGS_SELIC_MENSAL}")
        except Exception as e:
            resumo["selic_mensal"] = {"ok": False, "erro": str(e)[:200]}
        try:
            registra("selic", baixar_selic(), f"BCB/SGS {SGS_SELIC_DIARIA} (taxas diárias acumuladas)")
        except Exception as e:
            resumo["selic"] = {"ok": False, "erro": "Selic diária indisponível; mantida a série mensal. " + str(e)[:150]}
        try:
            registra("taxa_legal", baixar_mensal(SGS_TAXA_LEGAL, date(2024, 8, 1)), f"BCB/SGS {SGS_TAXA_LEGAL}")
        except Exception as e:
            resumo["taxa_legal"] = {"ok": False, "erro": str(e)[:200]}
        resumo["taxa_legal_calculada"] = {"ok": True, "meses": completar_taxa_legal()}
        db.cfg_gravar("indices_atualizados_em", db.agora())
        return {"ok": all(v.get("ok") for v in resumo.values()), "series": resumo}
    finally:
        _TRAVA.release()


def status():
    out = []
    for nome in ("ipca15", "selic", "taxa_legal", "ipca", "inpc"):
        r = db.um("SELECT COUNT(*) AS n, MIN(competencia) AS ini, MAX(competencia) AS fim FROM indices WHERE serie=?",
                  (nome,))
        ult = db.um("SELECT competencia, valor, fonte FROM indices WHERE serie=? ORDER BY competencia DESC LIMIT 1",
                    (nome,))
        out.append({"serie": nome, "nome": NOMES[nome], "meses": r["n"], "inicio": r["ini"], "fim": r["fim"],
                    "ultimo_valor": ult["valor"] if ult else None, "fonte": ult["fonte"] if ult else None})
    return {"series": out, "atualizado_em": db.cfg_ler("indices_atualizados_em")}


def tabela(nome, limite=36):
    return db.todos("SELECT competencia, valor, fonte FROM indices WHERE serie=? ORDER BY competencia DESC LIMIT ?",
                    (nome, limite))


def iniciar_atualizacao_automatica(intervalo_horas=12):
    def laco():
        time.sleep(5)
        while True:
            try:
                ult = db.cfg_ler("indices_atualizados_em")
                ultimo = horario.instante(ult)
                velho = (not ultimo or (horario.agora() - ultimo).total_seconds()
                         > intervalo_horas * 3600)
                if velho:
                    atualizar()
            except Exception:
                traceback.print_exc()
            time.sleep(1800)
    threading.Thread(target=laco, daemon=True, name="indices").start()
