"""Testes do motor de cálculo com séries sintéticas (valores conhecidos)."""
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import calculo as C  # noqa: E402


def serie_constante(valor, inicio=(1995, 1), fim=(2027, 12)):
    out, (y, m) = {}, inicio
    while (y, m) <= fim:
        out[f"{y:04d}-{m:02d}"] = valor
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def series(ipca15=0.5, selic=1.0, tl=0.4, ipca=0.45, inpc=0.42):
    return {"ipca15": serie_constante(ipca15), "selic": serie_constante(selic), "taxa_legal": serie_constante(tl),
            "ipca": serie_constante(ipca), "inpc": serie_constante(inpc)}


def perto(a, b, tol=1e-9):
    return abs(float(a) - float(b)) <= tol


def test_somente_correcao_pro_rata_meses_cheios():
    r = C.calcular({"criterio": "correcao", "data_calculo": "2023-03-01",
                    "parcelas": [{"valor": 1000, "data": "2023-01-01"}]}, series(ipca15=1.0))
    assert perto(r["parcelas"][0]["fator"], 1.01 ** 2)
    assert r["total"] == Decimal("1020.10")


def test_correcao_pro_rata_mes_incompleto():
    r = C.calcular({"criterio": "correcao", "data_calculo": "2023-03-15",
                    "parcelas": [{"valor": 1000, "data": "2023-01-01"}]}, series(ipca15=1.0))
    assert perto(r["parcelas"][0]["fator"], 1.01 ** 2 * 1.01 ** (14 / 31))


def test_correcao_mensal():
    r = C.calcular({"criterio": "correcao", "metodo_correcao": "mensal", "data_calculo": "2023-03-15",
                    "parcelas": [{"valor": 1000, "data": "2023-01-20"}]}, series(ipca15=1.0))
    assert perto(r["parcelas"][0]["fator"], 1.01 ** 2)   # jan e fev; março fica de fora


def test_legal_selic_ate_marco_e_taxa_legal_depois():
    r = C.calcular({"criterio": "legal", "data_calculo": "2024-10-01",
                    "parcelas": [{"valor": 1000, "data": "2024-01-01", "juros_desde": "2024-01-01"}]}, series())
    l = r["parcelas"][0]
    j_selic = 7 * 0.01 + 0.01 * 29 / 31            # jan-jul + 29 dias de agosto
    j_tl = 0.004 * 2 / 31 + 0.004                  # 30-31/08 + setembro
    f = 1.005 ** (2 / 31) * 1.005                  # sem correção no período da Selic
    assert perto(l["fator"], f)
    assert perto(l["juros_pct"], (j_selic + j_tl) * 100)
    assert l["total"] == C.dinheiro(1000 * f) + C.dinheiro(1000 * f * (j_selic + j_tl))
    assert C.criterios_texto(r) == [
        "Data de atualização: 01/10/2024 (correção monetária até 09/2024)",
        "Índice de correção: IPCA-15 (IBGE)",
        "Juros de mora: Taxa Legal (Lei 14.905/2024) com retroação do Tema 1368/STJ",
    ]


def test_resumo_usa_ultima_competencia_de_correcao_com_indice():
    s = series(ipca15=0.0)
    del s["ipca15"]["2026-11"]
    r = C.calcular({"data_calculo": "2026-11-19",
                    "parcelas": [{"valor": 100, "data": "2026-10-01", "juros_desde": "2026-10-01"}]}, s)
    assert C.para_json(r)["criterios_texto"] == [
        "Data de atualização: 19/11/2026 (correção monetária até 10/2026)",
        "Índice de correção: IPCA-15 (IBGE)",
        "Juros de mora: Taxa Legal (Lei 14.905/2024) com retroação do Tema 1368/STJ",
    ]


def test_correcao_antes_dos_juros_e_selic_sem_correcao():
    r = C.calcular({"criterio": "legal", "data_calculo": "2024-06-01",
                    "parcelas": [{"valor": 1000, "data": "2024-01-01", "juros_desde": "2024-03-01"}]}, series())
    l = r["parcelas"][0]
    assert perto(l["fator"], 1.005 ** 2)           # jan e fev só com correção
    assert perto(l["juros_pct"], 3.0)              # mar, abr, mai pela Selic


def test_cc1916_antes_de_2003():
    r = C.calcular({"criterio": "legal", "data_calculo": "2003-02-01",
                    "parcelas": [{"valor": 1000, "data": "2002-11-01", "juros_desde": "2002-11-01"}]}, series())
    l = r["parcelas"][0]
    j = 0.005 * 2 + 0.005 * 10 / 31 + 0.01 * 21 / 31
    assert perto(l["juros_pct"], j * 100)
    assert perto(l["fator"], 1.005 ** 2 * 1.005 ** (10 / 31))
    assert "1.062" in " ".join(C.criterios_texto(r))


def test_titulo_juros_fixos_ate_marco():
    r = C.calcular({"criterio": "titulo", "taxa_anterior": 1, "data_calculo": "2024-10-01",
                    "parcelas": [{"valor": 1000, "data": "2024-08-01", "juros_desde": "2024-08-01"}]},
                   series(ipca15=0.0, tl=0.5))
    l = r["parcelas"][0]
    assert perto(l["juros_pct"], (0.01 * 29 / 31 + 0.005 * 2 / 31 + 0.005) * 100)


def test_imputacao_art_354_juros_primeiro():
    base = {"criterio": "contratual", "taxa_anterior": 1, "taxa_posterior": 1, "data_calculo": "2024-12-01",
            "parcelas": [{"valor": 1000, "data": "2024-09-01", "juros_desde": "2024-09-01"}]}
    s = series(ipca15=0.0)
    r0 = C.calcular(base, s)
    assert r0["total"] == Decimal("1030.00")
    r1 = C.calcular({**base, "abatimentos": [{"valor": 20, "data": "2024-11-01"}]}, s)
    assert r1["abatimentos"][0]["juros"] == Decimal("20.00") and r1["abatimentos"][0]["capital"] == Decimal("0.00")
    assert r1["subtotal"] == Decimal("1010.00") and r1["abatido"] == Decimal("20.00")
    r2 = C.calcular({**base, "abatimentos": [{"valor": 520, "data": "2024-11-01"}]}, s)
    assert r2["abatimentos"][0]["capital"] == Decimal("500.00")
    assert r2["subtotal"] == Decimal("505.00")


def test_pagamento_excedente_gera_aviso_e_zera():
    r = C.calcular({"criterio": "correcao", "data_calculo": "2024-12-01",
                    "parcelas": [{"valor": 100, "data": "2024-09-01"}],
                    "abatimentos": [{"valor": 500, "data": "2024-10-01"}]}, series(ipca15=0.0))
    assert r["subtotal"] == Decimal("0.00")
    assert any("supera o débito" in a for a in r["avisos"])


def test_acrescimos_art_523():
    r = C.calcular({"criterio": "correcao", "data_calculo": "2024-12-01",
                    "parcelas": [{"valor": 1000, "data": "2024-12-01"}],
                    "acrescimos": [{"descricao": "Multa (art. 523, § 1º, do CPC)", "percentual": 10},
                                   {"descricao": "Honorários advocatícios (art. 523, § 1º, do CPC)", "percentual": 10}]},
                   series())
    assert r["subtotal"] == Decimal("1000.00")
    assert [a["valor"] for a in r["acrescimos"]] == [Decimal("100.00"), Decimal("100.00")]
    assert r["total"] == Decimal("1200.00")


def test_indice_faltante_avisa():
    s = series()
    s["ipca15"].pop("2025-03")
    r = C.calcular({"criterio": "correcao", "data_calculo": "2025-05-01",
                    "parcelas": [{"valor": 1000, "data": "2025-01-01"}]}, s)
    assert any("03/2025" in a for a in r["avisos"])
    assert perto(r["parcelas"][0]["fator"], 1.005 ** 3)


def test_entradas_em_formato_brasileiro():
    r = C.calcular({"criterio": "correcao", "data_calculo": "01/03/2023",
                    "parcelas": [{"valor": "R$ 1.234,56", "data": "01/01/2023"}]}, series(ipca15=0.0))
    assert r["total"] == Decimal("1234.56")


def test_extenso():
    casos = {
        "12345.67": "doze mil trezentos e quarenta e cinco reais e sessenta e sete centavos",
        "1000000": "um milhão de reais",
        "1200000": "um milhão e duzentos mil reais",
        "2000500": "dois milhões e quinhentos reais",
        "1.01": "um real e um centavo",
        "100": "cem reais",
        "0.5": "cinquenta centavos",
        "2001": "dois mil e um reais",
        "1100": "mil e cem reais",
        "1150": "mil cento e cinquenta reais",
        "21": "vinte e um reais",
        "115": "cento e quinze reais",
    }
    for v, esperado in casos.items():
        assert C.extenso_reais(Decimal(v)) == esperado, (v, C.extenso_reais(Decimal(v)))


def test_markup_passa_no_gerador():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "motor" / "sistema"))
    import gerar_peticao as G
    r = C.calcular({"criterio": "legal", "data_calculo": "2026-11-19", "autos": "0001234-56.2024.8.16.0021",
                    "parcelas": [{"descricao": "Condenação", "valor": 5000, "data": "2024-03-10",
                                  "juros_desde": "2024-04-02"},
                                 {"descricao": "Custas", "valor": 300, "data": "2024-03-12"}],
                    "abatimentos": [{"descricao": "Depósito judicial", "valor": 1000, "data": "2025-06-10"}],
                    "acrescimos": [{"descricao": "Multa (art. 523, § 1º, do CPC)", "percentual": 10}]}, series())
    cfg, blocos = G.ler_marcacao(C.markup(r, anexo=True))
    assert not G.checar_protocolo(cfg, blocos)
    assert blocos[0][0] == "ANEXO"
    cfg2, blocos2 = G.ler_marcacao(C.markup(r, anexo=False))
    assert cfg2["fecho"] == "nenhum" and not G.checar_protocolo(cfg2, blocos2)


def test_demonstrativo_sem_timbrado():
    """O demonstrativo sai sem o cabeçalho e o rodapé do timbrado: em arquivo próprio e anexado ao fim da peça."""
    import tempfile
    sistema = Path(__file__).resolve().parent.parent / "motor" / "sistema"
    sys.path.insert(0, str(sistema))
    import gerar_peticao as G
    from docx import Document
    r = C.calcular({"criterio": "legal", "data_calculo": "2026-11-21",
                    "parcelas": [{"valor": 500, "data": "2024-05-10", "juros_desde": "2024-05-10"}]}, series())

    def imagens(parte):
        return len(parte._element.xpath(".//*[local-name()='drawing' or local-name()='pict']"))

    with tempfile.TemporaryDirectory() as tmp:
        modelo = G.obter_modelo(G.localizar_timbrado(str(sistema / "timbrado_oficial_base64_NAO_EXCLUIR.txt")), tmp)
        peca = "@ENDERECAMENTO: Juízo\n@TITULO Cumprimento de sentença\nRequer o pagamento.\n@DATA: 21 de novembro de 2026\n"
        cfg, blocos = G.ler_marcacao(peca + C.markup(r, anexo=True))
        G.montar(blocos, cfg, modelo, f"{tmp}/peca.docx")
        secoes = Document(f"{tmp}/peca.docx").sections
        assert len(secoes) == 2
        assert imagens(secoes[0].header) and imagens(secoes[0].footer), "a peça mantém o timbrado"
        assert not imagens(secoes[1].header) and not imagens(secoes[1].footer), "o demonstrativo anexo sai sem timbrado"

        cfg, blocos = G.ler_marcacao(C.markup(r, anexo=False) + "@DATA: 21 de novembro de 2026\n")
        G.montar(blocos, cfg, modelo, f"{tmp}/dem.docx", sem_timbrado=True)
        for sec in Document(f"{tmp}/dem.docx").sections:
            assert not imagens(sec.header) and not imagens(sec.footer), "o demonstrativo avulso sai sem timbrado"


def test_planilha_de_debitos():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "motor" / "sistema"))
    import gerar_peticao as G
    r = C.calcular({"criterio": "legal", "data_calculo": "2026-11-21",
                    "parcelas": [{"valor": 500, "data": "2024-05-10", "juros_desde": "2024-05-10"}]}, series())
    assert C.rotulo_juros(r) == "Juros (Taxa Legal)"          # retroação do Tema 1368/STJ
    assert C.periodo_juros(r["parcelas"][0], r["parametros"]["data_calculo"]) == "10/05/2024 a 21/11/2026"
    j = C.para_json(r)
    assert j["rotulo_juros"] == "Juros (Taxa Legal)" and j["totais_parcelas"]["total"] == float(r["total"])
    _, blocos = G.ler_marcacao(C.markup(r, anexo=False))
    assert blocos[0] == ("TITULO", "Planilha de débitos judiciais")
    tabelas = [b[1] for b in blocos if b[0] == "TABELA"]
    assert tabelas[0][0] == ["Nº", "Descrição", "Data", "Valor original", "Valor corrigido", "Juros (Taxa Legal)",
                             "Período dos juros", "Total"]
    assert tabelas[0][1][6] == "10/05/2024 a 21/11/2026" and tabelas[0][-1][1] == "**Totais**"
    assert [l[0] for l in tabelas[1]] == ["Resumo", "Subtotal", "**Total geral**"]

    fixo = C.calcular({"criterio": "contratual", "taxa_anterior": 1, "taxa_posterior": 1, "data_calculo": "2026-11-21",
                       "parcelas": [{"valor": 100, "data": "2025-01-10", "juros_desde": "2025-01-10"}]}, series())
    assert C.rotulo_juros(fixo) == "Juros (1,00% a.m.)"
    sem = C.calcular({"criterio": "correcao", "data_calculo": "2026-11-21",
                      "parcelas": [{"valor": 100, "data": "2025-01-10"}]}, series())
    assert C.rotulo_juros(sem) == "Juros"
    assert C.periodo_juros(sem["parcelas"][0], "2026-11-21") == "sem juros"


if __name__ == "__main__":
    import inspect
    falhas = 0
    for nome, fn in sorted(inspect.getmembers(sys.modules[__name__], inspect.isfunction)):
        if nome.startswith("test_"):
            try:
                fn()
                print("ok  ", nome)
            except Exception as e:  # noqa: BLE001
                falhas += 1
                print("FALHA", nome, repr(e))
    sys.exit(1 if falhas else 0)
