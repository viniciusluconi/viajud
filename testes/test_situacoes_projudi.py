"""Mesa do Projudi nas duas situações (Aguardando ciência e Aguardando cumprimento), com a assinatura estável na ciência
e o seletor de situação na lista do aplicativo.

PLAYWRIGHT_BROWSERS_PATH=/opt/fl-intimacoes/ms-playwright ../venv/bin/python testes/test_situacoes_projudi.py
"""
from pathlib import Path

from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

from test_acoes_fila import pagina
from test_protocolo_projudi import AUTOS, DADOS, H, Tribunal, db, main, pipeline, sistemas

OUTRO = "0007777-11.2025.8.16.0021"
ANTIGO = "0005555-22.2025.8.16.0021"


def conferir_assinatura():
    antiga = {"destino": "Advogado", "parte_juizo": "Parte 1", "linhas": ["Parte 1"], "evento": "Despacho",
              "data_envio": "01/11/2026", "ultimo_dia_ciencia": "11/11/2026", "inicio_prazo": "", "final_prazo": ""}
    pendente = {**antiga, "situacao": "ciencia"}
    lida = {**antiga, "situacao": "cumprimento", "inicio_prazo": "12/11/2026", "final_prazo": "26/11/2026"}
    assert pipeline.assinatura([antiga]) == pipeline.assinatura([pendente]) == pipeline.assinatura([lida])
    assert pipeline.assinatura([pendente]) != pipeline.assinatura([{**pendente, "evento": "Sentença"}])
    # eproc: sem `situacao`, as datas do prazo continuam na assinatura.
    eproc = {"evento": "Intimação", "data_envio": "01/11/2026", "inicio_prazo": "02/11/2026", "final_prazo": "20/11/2026"}
    assert pipeline.assinatura([eproc]) != pipeline.assinatura([{**eproc, "final_prazo": "21/11/2026"}])
    # A lista nova traz outra data de "último dia" depois da ciência: vale o registro guardado.
    mescladas = pipeline.mesclar_intimacoes([{**lida, "ultimo_dia_ciencia": ""}], [antiga])
    assert mescladas[0]["situacao"] == "cumprimento" and mescladas[0]["ultimo_dia_ciencia"] == "11/11/2026"
    assert mescladas[0]["final_prazo"] == "26/11/2026"
    assert pipeline.assinatura(mescladas) == pipeline.assinatura([antiga])


def main_teste():
    db.iniciar()
    conferir_assinatura()
    admin = TestClient(main.app)
    admin.post("/api/setup", json={"nome": "Adm", "login": "adm", "senha": "testes"}, headers=H).raise_for_status()

    # Processo gravado por uma versão anterior (sem `situacao`), arquivado e fora da lista: a intimação foi aberta
    # direto no Projudi. Volta como "Aguardando cumprimento", com a mesma assinatura, e aparece na lista (o que está no
    # tribunal aparece no aplicativo; a marca de arquivado das versões anteriores cai).
    ato_antigo = {"destino": "Advogado", "parte_juizo": "Parte 1", "linhas": ["Parte 1"], "evento": "Sentença",
                  "data_envio": "01/11/2026", "ultimo_dia_ciencia": "11/11/2026", "inicio_prazo": "", "final_prazo": ""}
    ass_antiga = pipeline.assinatura([ato_antigo])
    db.executar("INSERT INTO processos(sistema, numero, dados, assinatura, assinatura_gerada, presente, arquivado, status) "
                "VALUES('projudi', ?, ?, ?, ?, 0, 1, 'concluido')",
                (ANTIGO, db.json_texto({"url": "", "intimacoes": [ato_antigo]}), ass_antiga, ass_antiga))

    tribunal, outro, antigo = Tribunal(), Tribunal(OUTRO), Tribunal(ANTIGO)
    tribunal.lidas_parciais = {2}            # Despacho 1 aguardando ciência; Despacho 2 já aberto
    outro.eventos, outro.lida = ["Decisão"], True
    antigo.eventos, antigo.lida = ["Sentença"], True
    nav = sistemas.navegador("projudi")
    nav._simular = lambda: tribunal.iniciar(nav, outro, antigo)
    nav.executar("simular")

    def atualizar():
        r = nav.executar("listar", pipeline.opcoes_lista("projudi"))
        assert not r["incompleta"] and not r["avisos"], r
        pipeline.gravar_lista("projudi", r["processos"], r["avisos"], "ok", marcar_ausentes=True)
        return {p["numero"]: p for p in admin.get("/api/fila?sistema=projudi").json()["itens"]}

    try:
        # Protocolo e renúncia pedem uma situação só.
        so_pendentes = nav.executar("listar", {"jaLidas": False, "incluirLidas": True})["processos"]
        assert [p["numero"] for p in so_pendentes] == [AUTOS]
        assert [i["situacao"] for i in so_pendentes[0]["intimacoes"]] == ["ciencia"]
        so_lidas = nav.executar("listar", {"jaLidas": True})["processos"]
        assert sorted(p["numero"] for p in so_lidas) == sorted([AUTOS, OUTRO, ANTIGO])

        itens = atualizar()
        situacoes = {i["evento"]: i["situacao"] for i in itens[AUTOS]["intimacoes"]}
        assert situacoes == {"Despacho 1": "ciencia", "Despacho 2": "cumprimento"}, situacoes
        assert [i["situacao"] for i in itens[OUTRO]["intimacoes"]] == ["cumprimento"]
        velho = itens[ANTIGO]
        assert velho["presente"] and not velho["nova_intimacao"] and velho["analise_atual"]
        assert not pipeline.carregar(velho["id"])["arquivado"]
        assert velho["intimacoes"][0]["situacao"] == "cumprimento"

        # A ciência do Despacho 1 não muda a assinatura: a peça gerada continua valendo.
        pid = itens[AUTOS]["id"]
        db.executar("UPDATE processos SET assinatura_gerada=assinatura, status='concluido' WHERE id=?", (pid,))
        antes = pipeline.carregar(pid)["assinatura"]
        tribunal.lida = True
        itens = atualizar()
        assert pipeline.carregar(pid)["assinatura"] == antes
        assert {i["situacao"] for i in itens[AUTOS]["intimacoes"]} == {"cumprimento"}
        assert itens[AUTOS]["analise_atual"] and not itens[AUTOS]["nova_intimacao"]

        # A análise informa a situação à IA.
        from app import analise
        pasta = Path(DADOS.name) / "pacote-teste"
        pasta.mkdir()
        md = analise.montar_pacote_md({"sistema": "projudi", "numero": AUTOS, "intimacoes": itens[AUTOS]["intimacoes"],
                                       "documentos": [], "eventos": []}, pasta)
        assert "situacao: aguardando cumprimento (já aberta, prazo correndo)" in md, md
        tribunal.lida = False                # volta ao cenário misto para a tela
        atualizar()
    finally:
        nav.executar("sair")

    erros = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pag = pagina(browser, admin, erros)
        situacao = pag.locator("#situacao-lista")
        expect(situacao).to_be_visible()
        expect(situacao.locator('[data-qtd-situacao="ciencia"]')).to_have_text("1")
        expect(situacao.locator('[data-qtd-situacao="cumprimento"]')).to_have_text("3")
        expect(pag.locator("#tbody tr[data-id]")).to_have_count(1)
        expect(pag.locator("#thead")).to_contain_text("Ciência até")
        expect(pag.locator("#tbody tr[data-id] .ev").first).to_have_text("Despacho 1")
        situacao.get_by_label("Aguardando cumprimento").check()
        expect(pag.locator("#tbody tr[data-id]")).to_have_count(3)
        expect(pag.locator("#thead")).not_to_contain_text("Ciência até")
        expect(pag.locator(f'#tbody tr[data-id="{pid}"] .ev')).to_have_text("Despacho 2")
        # Página do processo: a situação de cada intimação.
        pag.locator(f'#tbody tr[data-id="{pid}"] a.numero-processo').click()
        pag.goto(f"https://aplicativo.test/#processo/{pid}/intimacoes")
        expect(pag.locator(".intim").first).to_be_visible()
        texto = pag.locator("#proc-conteudo").inner_text()
        assert "Aguardando ciência" in texto and "Aguardando cumprimento (já aberta)" in texto, texto
        # eproc: o mesmo seletor, com os nomes do Painel do Advogado.
        pag.goto("https://aplicativo.test/#intimacoes/eproc")
        expect(pag.locator("#situacao-lista")).to_be_visible()
        expect(pag.get_by_label("Com prazo em aberto")).to_be_checked()
        expect(pag.get_by_label("Pendentes de citação/intimação")).not_to_be_checked()
        pag.goto("https://aplicativo.test/#intimacoes/projudi")
        expect(pag.locator("#situacao-lista")).to_be_visible()
        expect(pag.get_by_label("Aguardando cumprimento")).to_be_checked()
        browser.close()
    assert not erros, erros
    print("Projudi: Aguardando ciência e Aguardando cumprimento, assinatura estável e seletor de situação verificados.")


if __name__ == "__main__":
    main_teste()
