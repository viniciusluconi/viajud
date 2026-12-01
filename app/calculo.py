"""Motor de cálculo judicial do escritório (demonstrativo do art. 524 do CPC).

Critérios:
- Correção monetária pelo índice escolhido (IPCA-15 por padrão), desde a data-base de cada parcela,
  pro rata die (ou mês a mês, se escolhido).
- Juros de mora simples, sem capitalização, pro rata die, desde o termo inicial de cada parcela:
  * até 29/08/2024: Selic, sem cumulação com correção no mesmo período (art. 406 do CC; Tema 1.368/STJ),
    ou taxa fixa do título; antes de 11/01/2003, 0,5% a.m. (art. 1.062 do CC/1916) quando o critério for a Selic;
  * desde 30/08/2024 (vigência da Lei 14.905/2024): taxa legal (art. 406, §§ 1º a 3º, do CC; Res. CMN 5.171/2024)
    ou taxa fixa.
- Pagamentos parciais: imputação primeiro nos juros e depois no capital (art. 354 do CC), dívidas mais antigas antes.
- Acréscimos percentuais (multa e honorários do art. 523, § 1º, do CPC etc.) sobre o débito atualizado.
"""
import calendar
import re
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP

from . import horario

MARCO = date(2024, 8, 30)      # vigência da Lei 14.905/2024
CC2002 = date(2003, 1, 11)     # vigência do Código Civil de 2002

INDICES = {"ipca15": "IPCA-15 (IBGE)", "ipca": "IPCA (IBGE)", "inpc": "INPC (IBGE)"}
JUROS = {"selic": "Selic", "taxa_legal": "taxa legal", "fixo": "taxa fixa", "nenhum": "sem juros"}
CRITERIOS = {
    "legal": {
        "nome": "Legal: Lei 14.905/2024 e Tema 1.368/STJ",
        "descricao": "Até 29/08/2024, Selic (sem correção em separado); desde 30/08/2024, índice + taxa legal.",
        "valores": {"juros_anterior": "selic", "juros_posterior": "taxa_legal"},
    },
    "titulo": {
        "nome": "Título judicial: índice + juros fixos até 29/08/2024, depois taxa legal",
        "descricao": "Quando a sentença fixou juros de 1% a.m.; a partir da Lei 14.905/2024, taxa legal.",
        "valores": {"juros_anterior": "fixo", "juros_posterior": "taxa_legal"},
    },
    "contratual": {
        "nome": "Contratual: índice + juros fixos em todo o período",
        "descricao": "Juros convencionados no contrato, aplicados em todo o período.",
        "valores": {"juros_anterior": "fixo", "juros_posterior": "fixo"},
    },
    "correcao": {
        "nome": "Somente correção monetária",
        "descricao": "Sem juros de mora.",
        "valores": {"juros_anterior": "nenhum", "juros_posterior": "nenhum"},
    },
}
METODOS = {"pro_rata": "pro rata die", "mensal": "mês a mês"}
SERIES_TODAS = ("ipca15", "ipca", "inpc", "selic", "taxa_legal")
NOME_SERIE = {"ipca15": "IPCA-15", "ipca": "IPCA", "inpc": "INPC", "selic": "Selic", "taxa_legal": "Taxa legal"}
CENT = Decimal("0.01")


class ErroCalculo(ValueError):
    pass


# --------------------------------------------------------------------------- #
# Entrada
# --------------------------------------------------------------------------- #
def _data(v, campo, opcional=False):
    if v in (None, "") and opcional:
        return None
    if isinstance(v, datetime):
        return (v.astimezone(horario.BRASIL) if v.tzinfo else v).date()
    if isinstance(v, date):
        return v
    s = str(v or "").strip()
    if len(s) > 10 and s[10] in "T ":
        try:
            d = datetime.fromisoformat(s)
            return (d.astimezone(horario.BRASIL) if d.tzinfo else d).date()
        except ValueError:
            pass
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y", "%d.%m.%Y"):
        try:
            return datetime.strptime(s[:10] if fmt == "%Y-%m-%d" else s, fmt).date()
        except ValueError:
            pass
    raise ErroCalculo(f"Data inválida em {campo}: «{v}».")


def _numero(v, campo):
    if isinstance(v, bool):
        raise ErroCalculo(f"Valor inválido em {campo}.")
    if isinstance(v, (int, float, Decimal)):
        return float(v)
    s = str(v or "").strip().replace("R$", "").replace("%", "").replace(" ", "").replace(" ", "")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", s):
        s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        raise ErroCalculo(f"Valor inválido em {campo}: «{v}».")


def normalizar(e):
    e = dict(e or {})
    criterio = e.get("criterio") or "legal"
    if criterio not in CRITERIOS:
        raise ErroCalculo("Critério de cálculo desconhecido.")
    p = {"criterio": criterio, "taxa_anterior": 1.0, "taxa_posterior": 1.0}
    p.update(CRITERIOS[criterio]["valores"])
    for k in ("juros_anterior", "juros_posterior"):
        if e.get(k):
            p[k] = e[k]
    if p["juros_anterior"] not in ("selic", "fixo", "nenhum"):
        raise ErroCalculo("Juros anteriores a 30/08/2024: use selic, fixo ou nenhum.")
    if p["juros_posterior"] not in ("taxa_legal", "fixo", "nenhum"):
        raise ErroCalculo("Juros a partir de 30/08/2024: use taxa_legal, fixo ou nenhum.")
    for k in ("taxa_anterior", "taxa_posterior"):
        if e.get(k) not in (None, ""):
            p[k] = _numero(e[k], "taxa de juros")
            if not 0 <= p[k] <= 20:
                raise ErroCalculo("Taxa de juros mensal fora do intervalo de 0% a 20%.")
    p["indice"] = e.get("indice") or "ipca15"
    p["indice_anterior"] = e.get("indice_anterior") or p["indice"]
    for k in ("indice", "indice_anterior"):
        if p[k] not in INDICES:
            raise ErroCalculo("Índice de correção desconhecido (use ipca15, ipca ou inpc).")
    p["metodo_correcao"] = e.get("metodo_correcao") or "pro_rata"
    if p["metodo_correcao"] not in METODOS:
        raise ErroCalculo("Método de correção desconhecido (pro_rata ou mensal).")
    p["data_calculo"] = _data(e.get("data_calculo") or horario.hoje(), "data do cálculo")

    p["parcelas"] = []
    for n, pc in enumerate(e.get("parcelas") or [], 1):
        valor = _numero(pc.get("valor"), f"parcela {n}")
        if valor <= 0:
            raise ErroCalculo(f"A parcela {n} precisa de valor positivo.")
        p["parcelas"].append({
            "descricao": (str(pc.get("descricao") or "").strip() or f"Parcela {n}")[:160],
            "valor": valor,
            "data": _data(pc.get("data"), f"parcela {n} (data-base)"),
            "juros_desde": None if pc.get("sem_juros") else _data(pc.get("juros_desde"), f"parcela {n} (juros desde)", True),
        })
    if not p["parcelas"]:
        raise ErroCalculo("Informe ao menos uma parcela.")
    p["abatimentos"] = []
    for n, ab in enumerate(e.get("abatimentos") or [], 1):
        valor = _numero(ab.get("valor"), f"abatimento {n}")
        if valor <= 0:
            raise ErroCalculo(f"O abatimento {n} precisa de valor positivo.")
        p["abatimentos"].append({
            "descricao": (str(ab.get("descricao") or "").strip() or "Pagamento")[:160],
            "valor": valor,
            "data": _data(ab.get("data"), f"abatimento {n}"),
        })
    p["acrescimos"] = []
    for n, ac in enumerate(e.get("acrescimos") or [], 1):
        pct = _numero(ac.get("percentual"), f"acréscimo {n}")
        if not 0 < pct <= 100:
            raise ErroCalculo(f"Percentual do acréscimo {n} fora do intervalo.")
        p["acrescimos"].append({"descricao": (str(ac.get("descricao") or "").strip() or f"Acréscimo {n}")[:160],
                                "percentual": pct})
    for k in ("autos", "credor", "devedor", "titulo"):
        p[k] = str(e.get(k) or "").strip()[:200]
    return p


# --------------------------------------------------------------------------- #
# Calendário
# --------------------------------------------------------------------------- #
def _comp(d):
    return f"{d.year:04d}-{d.month:02d}"


def _mes_seguinte(d):
    return date(d.year + 1, 1, 1) if d.month == 12 else date(d.year, d.month + 1, 1)


def _fracoes(a, b):
    """(competência, fração do mês) de cada mês civil coberto por [a, b)."""
    d = a
    while d < b:
        f = min(b, _mes_seguinte(d))
        yield _comp(d), (f - d).days / calendar.monthrange(d.year, d.month)[1]
        d = f


def _meses(a, b):
    """Competências do mês de a (inclusive) ao mês de b (exclusive)."""
    c, fim = date(a.year, a.month, 1), date(b.year, b.month, 1)
    while c < fim:
        yield _comp(c)
        c = _mes_seguinte(c)


# --------------------------------------------------------------------------- #
# Motor
# --------------------------------------------------------------------------- #
class Motor:
    def __init__(self, p, series=None):
        self.p = p
        if series is None:
            from . import indices
            series = {n: indices.serie(n) for n in SERIES_TODAS}
        self.series = series
        self.faltas = {}
        self.usados = {}
        self.regras_usadas = set()

    def _v(self, serie, c):
        s = self.series.get(serie) or {}
        v = s.get(c)
        self.usados.setdefault(c, {})[serie] = v
        if v is None:
            self.faltas.setdefault(serie, set()).add(c)
            return 0.0
        return v

    def regra(self, d, corr_on, jur_on):
        p = self.p
        if d < MARCO:
            idx, tj, tx = p["indice_anterior"], p["juros_anterior"], p["taxa_anterior"]
            if tj == "selic" and d < CC2002:
                tj, tx = "cc1916", 0.5
        else:
            idx, tj, tx = p["indice"], p["juros_posterior"], p["taxa_posterior"]
        if not jur_on:
            tj = "nenhum"
        if not corr_on or tj == "selic":     # a Selic já engloba a correção (Tema 1.368/STJ)
            idx = None
        return idx, tj, tx

    def fatores(self, a, b, cd, jd, periodos=None):
        """Fator de correção F e juros simples acumulados J (fração) no intervalo [a, b)."""
        F, J = 1.0, 0.0
        if b <= a:
            return F, J
        quebras = sorted({x for x in (cd, jd, MARCO, CC2002) if x and a < x < b})
        pontos = [a, *quebras, b]
        for s, e in zip(pontos, pontos[1:]):
            idx, tj, tx = self.regra(s, cd is not None and s >= cd, jd is not None and s >= jd)
            fs, js = 1.0, 0.0
            if idx:
                if self.p["metodo_correcao"] == "mensal":
                    for c in _meses(s, e):
                        fs *= 1 + self._v(idx, c) / 100
                else:
                    for c, fr in _fracoes(s, e):
                        fs *= (1 + self._v(idx, c) / 100) ** fr
            if tj != "nenhum":
                for c, fr in _fracoes(s, e):
                    r = self._v(tj, c) if tj in ("selic", "taxa_legal") else tx
                    js += r / 100 * fr
            F *= fs
            J += js
            self.regras_usadas.add((idx, tj, tx if tj in ("fixo", "cc1916") else None))
            if periodos is not None and (idx or tj != "nenhum"):
                periodos.append({"inicio": s.isoformat(), "fim": e.isoformat(), "correcao": idx, "juros": tj,
                                 "taxa": tx if tj in ("fixo", "cc1916") else None,
                                 "fator": fs, "juros_pct": js * 100})
        return F, J


def dinheiro(x):
    return Decimal(repr(float(x))).quantize(CENT, rounding=ROUND_HALF_UP)


def calcular(entrada, series=None):
    p = normalizar(entrada)
    m = Motor(p, series)
    T = p["data_calculo"]
    avisos = []

    linhas, comps = [], []
    for i, pc in enumerate(p["parcelas"]):
        if pc["data"] > T:
            avisos.append(f"«{pc['descricao']}» tem data-base posterior à data do cálculo: entra pelo valor nominal.")
        ref = min(pc["data"], pc["juros_desde"]) if pc["juros_desde"] else pc["data"]
        periodos = []
        F, J = m.fatores(ref, T, pc["data"], pc["juros_desde"], periodos)
        corr = dinheiro(pc["valor"] * F)
        jur = dinheiro(pc["valor"] * F * J)
        linhas.append({
            "descricao": pc["descricao"], "data": pc["data"].isoformat(),
            "juros_desde": pc["juros_desde"].isoformat() if pc["juros_desde"] else None,
            "valor": dinheiro(pc["valor"]), "fator": F, "valor_corrigido": corr,
            "juros_pct": J * 100, "juros_valor": jur, "total": corr + jur, "periodos": periodos,
        })
        comps.append({"i": i, "data": pc["data"], "principal": pc["valor"], "juros": 0.0, "ref": ref,
                      "cd": pc["data"], "jd": pc["juros_desde"]})
    bruto = sum((l["total"] for l in linhas), Decimal(0))

    def avancar(c, ate):
        if c["ref"] < ate:
            F, J = m.fatores(c["ref"], ate, c["cd"], c["jd"])
            c["juros"] = F * (c["juros"] + c["principal"] * J)
            c["principal"] *= F
            c["ref"] = ate

    abat = []
    if p["abatimentos"]:
        for ab in sorted(p["abatimentos"], key=lambda x: x["data"]):
            dp = ab["data"]
            if dp > T:
                avisos.append(f"Abatimento de {fmt_data(dp)} é posterior à data do cálculo e não foi considerado.")
                continue
            for c in comps:
                avancar(c, dp)
            ordem = sorted(comps, key=lambda c: (c["data"] > dp, c["data"], c["i"]))
            saldo_antes = sum(c["principal"] + c["juros"] for c in comps if c["data"] <= dp)
            x, ij, ic = ab["valor"], 0.0, 0.0
            for c in ordem:
                t = min(x, c["juros"]); c["juros"] -= t; x -= t; ij += t
            for c in ordem:
                t = min(x, c["principal"]); c["principal"] -= t; x -= t; ic += t
            if x > 0.005:
                avisos.append(f"O pagamento de {fmt_data(dp)} supera o débito em {fmt_moeda(dinheiro(x))}.")
            abat.append({"descricao": ab["descricao"], "data": dp.isoformat(), "valor": dinheiro(ab["valor"]),
                         "saldo_antes": dinheiro(saldo_antes), "juros": dinheiro(ij), "capital": dinheiro(ic),
                         "saldo_depois": dinheiro(max(saldo_antes - ij - ic, 0))})
        for c in comps:
            avancar(c, T)
        liquido = dinheiro(max(sum(c["principal"] + c["juros"] for c in comps), 0))
        abatido = bruto - liquido
    else:
        liquido, abatido = bruto, Decimal(0)

    acres = [{"descricao": a["descricao"], "percentual": a["percentual"],
              "valor": dinheiro(float(liquido) * a["percentual"] / 100)} for a in p["acrescimos"]]
    total = liquido + sum((a["valor"] for a in acres), Decimal(0))

    for serie, comps_faltando in sorted(m.faltas.items()):
        ultimo = max(m.series.get(serie) or {"0000-00": 0})
        recentes = sorted(c for c in comps_faltando if c > ultimo)
        antigos = sorted(c for c in comps_faltando if c <= ultimo)
        nome = NOME_SERIE.get(serie, serie)
        if recentes:
            avisos.append(f"{nome} de {', '.join(fmt_comp(c) for c in recentes)} ainda não divulgado: o cálculo vai até "
                          f"o último índice publicado ({fmt_comp(ultimo) if ultimo != '0000-00' else 'nenhum'}), com "
                          f"variação nula no período seguinte.")
        if antigos:
            avisos.append(f"{nome} sem valor para {', '.join(fmt_comp(c) for c in antigos)}: considerado 0%. "
                          f"Atualize os índices ou confira as datas.")

    usados_series = sorted({s for v in m.usados.values() for s in v})
    # só as séries aplicadas em cada competência; as demais saem como "–" (e não como "não divulgado")
    tabela_indices = [{"competencia": c, **{s: m.usados[c][s] for s in usados_series if s in m.usados[c]}}
                      for c in sorted(m.usados)]
    return {
        "parametros": _parametros_saida(p),
        "parcelas": linhas,
        "abatimentos": abat,
        "bruto": bruto,
        "abatido": abatido,
        "subtotal": liquido,
        "acrescimos": acres,
        "total": total,
        "avisos": avisos,
        "regras": sorted([list(r) for r in m.regras_usadas], key=str),
        "series_usadas": usados_series,
        "indices": tabela_indices,
    }


def _parametros_saida(p):
    out = {k: v for k, v in p.items() if k not in ("parcelas", "abatimentos", "acrescimos")}
    out["data_calculo"] = p["data_calculo"].isoformat()
    return out


# --------------------------------------------------------------------------- #
# Formatação
# --------------------------------------------------------------------------- #
def fmt_moeda(v):
    v = Decimal(v).quantize(CENT, rounding=ROUND_HALF_UP)
    s = f"{abs(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"-R$ {s}" if v < 0 else f"R$ {s}"


def fmt_num(v, casas):
    if v is None:
        return "–"
    s = f"{float(v):,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return s


def fmt_data(d):
    if isinstance(d, str):
        d = date.fromisoformat(d)
    return f"{d:%d/%m/%Y}"


def fmt_comp(c):
    return f"{c[5:]}/{c[:4]}"


UNI = ["", "um", "dois", "três", "quatro", "cinco", "seis", "sete", "oito", "nove", "dez", "onze", "doze", "treze",
       "quatorze", "quinze", "dezesseis", "dezessete", "dezoito", "dezenove"]
DEZ = ["", "", "vinte", "trinta", "quarenta", "cinquenta", "sessenta", "setenta", "oitenta", "noventa"]
CEM = ["", "cento", "duzentos", "trezentos", "quatrocentos", "quinhentos", "seiscentos", "setecentos",
       "oitocentos", "novecentos"]
ESCALAS = [("", ""), ("mil", "mil"), ("milhão", "milhões"), ("bilhão", "bilhões"), ("trilhão", "trilhões")]


def _ate_mil(n):
    if n == 100:
        return "cem"
    c, r = divmod(n, 100)
    partes = [CEM[c]] if c else []
    if r:
        if r < 20:
            partes.append(UNI[r])
        else:
            d, u = divmod(r, 10)
            partes.append(DEZ[d] + (f" e {UNI[u]}" if u else ""))
    return " e ".join(partes)


def _inteiro_extenso(n):
    if n == 0:
        return "zero"
    grupos = []
    i = 0
    while n:
        n, g = divmod(n, 1000)
        if g:
            grupos.append((i, g))
        i += 1
    grupos.reverse()
    textos = []
    for escala, g in grupos:
        if escala == 1:
            t = "mil" if g == 1 else f"{_ate_mil(g)} mil"
        elif escala >= 2:
            sing, plur = ESCALAS[escala]
            t = f"{_ate_mil(g)} {sing if g == 1 else plur}"
        else:
            t = _ate_mil(g)
        textos.append((g, t))
    saida = textos[0][1]
    for k, (g, t) in enumerate(textos[1:], 1):
        ultimo = k == len(textos) - 1
        saida += (" e " if ultimo and (g < 100 or g % 100 == 0) else " ") + t
    return saida


def extenso_reais(v):
    v = Decimal(v).quantize(CENT, rounding=ROUND_HALF_UP)
    inteiro = int(v)
    centavos = int((v - inteiro) * 100)
    partes = []
    if inteiro:
        txt = _inteiro_extenso(inteiro)
        de = inteiro >= 1_000_000 and inteiro % 1_000_000 == 0
        partes.append(f"{txt}{' de' if de else ''} {'real' if inteiro == 1 else 'reais'}")
    if centavos:
        partes.append(f"{_inteiro_extenso(centavos)} {'centavo' if centavos == 1 else 'centavos'}")
    if not partes:
        return "zero real"
    return " e ".join(partes)


def moeda_extenso(v):
    return f"{fmt_moeda(v)} ({extenso_reais(v)})"


# --------------------------------------------------------------------------- #
# Texto para a peça e demonstrativo (marcação do gerador)
# --------------------------------------------------------------------------- #
def criterios_texto(r):
    """Resumo do cálculo para a tela, a peça e o demonstrativo."""
    p = r["parametros"]
    data = fmt_data(p["data_calculo"])
    ultima = max((linha["competencia"] for linha in r["indices"]
                  if any(linha.get(idx) is not None for idx in INDICES)), default=None)
    if ultima:
        data += f" (correção monetária até {fmt_comp(ultima)})"

    periodos = [periodo for parcela in r["parcelas"] for periodo in parcela["periodos"]]
    indices = {periodo["correcao"] for periodo in periodos if periodo["correcao"]}
    if len(indices) > 1:
        indice = (f"{INDICES[p['indice_anterior']]} até 29/08/2024 e "
                  f"{INDICES[p['indice']]} desde 30/08/2024")
    elif indices:
        indice = INDICES[indices.pop()]
    else:
        indice = "Sem correção em separado"

    taxa_legal = "Taxa Legal (Lei 14.905/2024)"
    tipos = {periodo["juros"] for periodo in periodos}
    partes = []
    if "cc1916" in tipos:
        partes.append("0,5% ao mês até 10/01/2003 (art. 1.062 do CC/1916)")
    if "selic" in tipos and "taxa_legal" not in tipos:
        partes.append("Selic até 29/08/2024 (Tema 1368/STJ)")
    if "fixo" in tipos:
        taxas = {periodo["taxa"] for periodo in periodos if periodo["juros"] == "fixo"}
        if len(taxas) == 1 and tipos <= {"fixo", "nenhum"}:
            partes.append(f"{fmt_num(taxas.pop(), 2)}% ao mês")
        else:
            for anterior, limite in ((True, "até 29/08/2024"), (False, "desde 30/08/2024")):
                if any(pp["juros"] == "fixo" and (pp["inicio"] < MARCO.isoformat()) == anterior for pp in periodos):
                    taxa = p["taxa_anterior"] if anterior else p["taxa_posterior"]
                    partes.append(f"{fmt_num(taxa, 2)}% ao mês {limite}")
    if "taxa_legal" in tipos:
        if p["juros_anterior"] == "selic":
            taxa_legal += " com retroação do Tema 1368/STJ"
        elif "fixo" in tipos:
            taxa_legal += " desde 30/08/2024"
        partes.append(taxa_legal)
    juros = " e ".join(partes) or "Sem juros"
    return [f"Data de atualização: {data}", f"Índice de correção: {indice}", f"Juros de mora: {juros}"]


CASAS_INDICE = {"ipca15": 2, "ipca": 2, "inpc": 2, "selic": 4, "taxa_legal": 6}


def _celula_indice(linha, s):
    if s not in linha:
        return "–"
    if linha[s] is None:
        return "não divulgado"
    return fmt_num(linha[s], CASAS_INDICE[s])


def placeholders(r):
    return {
        "TOTAL_CALCULO": moeda_extenso(r["total"]),
        "TOTAL_CALCULO_NUMERO": fmt_moeda(r["total"]),
        "SUBTOTAL_CALCULO": moeda_extenso(r["subtotal"]),
        "DATA_CALCULO": fmt_data(r["parametros"]["data_calculo"]),
    }


def _celula(t):
    return str(t).replace("|", "/").strip()


def _linha(*cels):
    return "| " + " | ".join(_celula(c) for c in cels) + " |"


TITULO_PLANILHA = "Planilha de débitos judiciais"


def rotulo_juros(r):
    """Nome curto dos juros para o cabeçalho da coluna: "Juros (Taxa Legal)", "Juros (1,00% a.m.)"…"""
    periodos = [pp for parcela in r["parcelas"] for pp in parcela["periodos"]]
    tipos = {pp["juros"] for pp in periodos} - {"nenhum"}
    if {"selic", "taxa_legal"} <= tipos:           # retroação do Tema 1368/STJ: a taxa legal rege o cálculo
        tipos.discard("selic")
    nomes = []
    if "cc1916" in tipos:
        nomes.append("CC/1916")
    if "selic" in tipos:
        nomes.append("Selic")
    if "fixo" in tipos:
        taxas = {pp["taxa"] for pp in periodos if pp["juros"] == "fixo"}
        nomes.append(f"{fmt_num(taxas.pop(), 2)}% a.m." if len(taxas) == 1 else "taxa fixa")
    if "taxa_legal" in tipos:
        nomes.append("Taxa Legal")
    return f"Juros ({' e '.join(nomes)})" if nomes else "Juros"


def periodo_juros(linha, data_calculo):
    if not linha["juros_desde"]:
        return "sem juros"
    return f"{fmt_data(linha['juros_desde'])} a {fmt_data(data_calculo)}"


def totais_parcelas(r):
    soma = lambda k: sum((l[k] for l in r["parcelas"]), Decimal(0))  # noqa: E731
    return {"valor": soma("valor"), "valor_corrigido": soma("valor_corrigido"), "juros_valor": soma("juros_valor"),
            "total": soma("total")}


def markup(r, anexo=True):
    """Marcação da planilha de débitos para o gerar_peticao.py.

    anexo=True  -> para ir ao final da peça (após @ANEXO, sem novo fecho);
    anexo=False -> documento próprio, com local, data e assinaturas (sem 'Termos em que').
    """
    p = r["parametros"]
    dc = p["data_calculo"]
    L = []
    if anexo:
        L += ["@ANEXO", "@QUEBRA"]
    else:
        L += ["@FECHO: nenhum"]
    L.append("@TITULO " + (p.get("titulo") or TITULO_PLANILHA))
    cab = []
    if p.get("autos"):
        cab.append(f"**Autos nº:** {p['autos']}")
    if p.get("credor"):
        cab.append(f"**Credor:** {p['credor']}")
    if p.get("devedor"):
        cab.append(f"**Devedor:** {p['devedor']}")
    for f in criterios_texto(r):
        rotulo, _, valor = f.partition(": ")
        cab.append(f"**{rotulo}:** {valor}")
    L += [f"@SEMRECUO {c}" for c in cab]

    L.append(_linha("Nº", "Descrição", "Data", "Valor original", "Valor corrigido", rotulo_juros(r),
                    "Período dos juros", "Total"))
    for i, l in enumerate(r["parcelas"], 1):            # valores em reais, sem "R$", como na planilha da tela
        L.append(_linha(str(i), l["descricao"], fmt_data(l["data"]), fmt_num(l["valor"], 2),
                        fmt_num(l["valor_corrigido"], 2), fmt_num(l["juros_valor"], 2), periodo_juros(l, dc),
                        fmt_num(l["total"], 2)))
    t = totais_parcelas(r)
    L.append(_linha("", "**Totais**", "", f"**{fmt_num(t['valor'], 2)}**", f"**{fmt_num(t['valor_corrigido'], 2)}**",
                    f"**{fmt_num(t['juros_valor'], 2)}**", "", f"**{fmt_num(t['total'], 2)}**"))

    if r["abatimentos"]:
        L.append("# Abatimentos")
        L.append(_linha("Data", "Descrição", "Valor pago", "Imputado nos juros", "Imputado no capital"))
        for a in r["abatimentos"]:
            L.append(_linha(fmt_data(a["data"]), a["descricao"], fmt_moeda(a["valor"]), fmt_moeda(a["juros"]),
                            fmt_moeda(a["capital"])))

    L.append("@ESPACO")                   # separa as tabelas (linhas "|" seguidas viram uma tabela só)
    L.append(_linha("Resumo", "Valor"))
    if r["abatimentos"]:
        L.append(_linha("Total das parcelas atualizadas", fmt_moeda(r["bruto"])))
        L.append(_linha(f"(-) Abatimentos atualizados até {fmt_data(dc)}", fmt_moeda(-r["abatido"])))
    L.append(_linha("Subtotal", fmt_moeda(r["subtotal"])))
    for a in r["acrescimos"]:
        L.append(_linha(f"{a['descricao']} ({fmt_num(a['percentual'], 2)}%)", fmt_moeda(a["valor"])))
    L.append(_linha("**Total geral**", f"**{fmt_moeda(r['total'])}**"))
    # A planilha termina no total geral. O valor por extenso, a tabela de índices
    # mensais e as fontes saíram do documento por decisão do escritório; os dados
    # continuam no resultado do cálculo (para_json) e na planilha da tela.
    return "\n".join(L) + "\n"


def para_json(r):
    """Resultado serializável (Decimal -> float), para a API."""
    def conv(o):
        if isinstance(o, Decimal):
            return float(o)
        if isinstance(o, dict):
            return {k: conv(v) for k, v in o.items()}
        if isinstance(o, (list, tuple)):
            return [conv(v) for v in o]
        return o
    out = conv(r)
    out["placeholders"] = placeholders(r)
    out["criterios_texto"] = criterios_texto(r)
    out["rotulo_juros"] = rotulo_juros(r)
    out["totais_parcelas"] = conv(totais_parcelas(r))
    return out


def opcoes():
    return {
        "criterios": [{"id": k, "nome": v["nome"], "descricao": v["descricao"], **v["valores"]}
                      for k, v in CRITERIOS.items()],
        "indices": [{"id": k, "nome": v} for k, v in INDICES.items()],
        "metodos": [{"id": k, "nome": v} for k, v in METODOS.items()],
        "marco": MARCO.isoformat(),
    }
