"""Protocolo em lote pela lista, com banco temporário e Projudi simulado."""
import os
from urllib.parse import urlsplit

from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

from test_protocolo_projudi import H, Tribunal, aguardar, certificado_teste, db, gerar, main, pipeline, protocolo, sistemas

from app import cripto
from app.config import SISTEMAS

LOTE = "/api/fila/projudi/protocolos"


def main_teste():
    db.iniciar()
    # O painel só lista os tribunais com acesso cadastrado; a tela de teste usa todos eles.
    for sistema in SISTEMAS:
        cripto.segredo_gravar(f"{sistema}_usuario", "teste")
        cripto.segredo_gravar(f"{sistema}_senha", "teste")
    admin, equipe = TestClient(main.app), TestClient(main.app)
    admin.post("/api/setup", json={"nome": "Admin", "login": "adm", "senha": "testes"}, headers=H).raise_for_status()
    admin.post("/api/usuarios", json={"nome": "Equipe", "login": "eq", "senha": "testes"}, headers=H).raise_for_status()
    equipe.post("/api/login", json={"login": "eq", "senha": "testes"}, headers=H).raise_for_status()
    casos = [Tribunal(f"000000{n}-11.2025.8.16.0001") for n in range(1, 5)]
    for n, caso in enumerate(casos, 1):
        caso.recibo = f"08640051272026112000000{n}"
        caso.exibir_atribuicao = False
    assert not sistemas.Navegador._perfil_advogado({"atribuicao": "Gerente de escritório", "mesa_advogado": True})
    assert not sistemas.Navegador._perfil_advogado({"atribuicao": ""})
    nav = sistemas.navegador("projudi")
    nav._simular = lambda: casos[0].iniciar(nav, *casos[1:])
    nav.executar("simular")
    try:
        lista = nav.executar("listar", {})
        pipeline.gravar_lista("projudi", lista["processos"], [], "ok")
        ids = [db.um("SELECT id FROM processos WHERE numero=?", (c.numero,))["id"] for c in casos]
        for n, pid in enumerate(ids[:3]):
            gerar(pid, com_calculo=n == 0)
        db.executar("UPDATE processos SET resultado=? WHERE id=?",
                    (db.json_texto({"peca": "Requer o cancelamento da audiência."}), ids[1]))
        eid = db.executar("INSERT INTO processos(sistema,numero,presente) VALUES('eproc',?,1)", (casos[0].numero,))[0]
        assert TestClient(main.app).post(LOTE + "/previa", json={"ids": ids}, headers=H).status_code == 401
        assert equipe.post(LOTE, json={}).status_code == 403
        previa = equipe.post(LOTE + "/previa", json={"ids": [*ids, eid, ids[0]]}, headers=H).json()
        assert [i["id"] for i in previa["itens"]] == [*ids, eid] and previa["certificado"] is None
        assert "Projudi" in previa["itens"][-1]["motivo"] and "peça pronta" in previa["itens"][-2]["motivo"]

        def servir_aplicativo(route):
            req = route.request
            url = urlsplit(req.url)
            if url.hostname != "aplicativo.test":
                return route.abort()
            cabecalhos = {k: v for k, v in req.headers.items() if k in ("x-viajud", "content-type")}
            resp = equipe.request(req.method, url.path, params=url.query, headers=cabecalhos, content=req.post_data_buffer)
            route.fulfill(status=resp.status_code, content_type=resp.headers.get("content-type"), body=resp.content)

        with sync_playwright() as pw:
            navegador = pw.chromium.launch()
            pag = navegador.new_page()
            pag.route("**/*", servir_aplicativo)
            pag.goto("http://aplicativo.test/")
            # O sistema é escolhido no painel. O item Intimações não abre página: só expande (se estiver recolhido).
            if pag.locator('[data-p=intimacoes]').get_attribute("aria-expanded") != "true":
                pag.locator('[data-p=intimacoes]').click()
            pag.locator('#submenu-intimacoes [data-sub=eproc]').click()     # TJPR › Eproc (subitem)
            pag.locator(f'input[data-sel="{eid}"]').check()
            expect(pag.locator('[data-lote=protocolar]')).to_have_count(0)
            if pag.locator('[data-p=intimacoes]').get_attribute("aria-expanded") != "true":
                pag.locator('[data-p=intimacoes]').click()
            pag.locator('#submenu-intimacoes [data-sub=projudi]').click()   # TJPR › Projudi (subitem)
            pag.locator(f'input[data-sel="{ids[0]}"]').first.wait_for()   # uma linha por intimação
            pag.locator('#sel-todos').check()
            acao = pag.locator("#barra-sel").get_by_role("button", name="Assinar e protocolar", exact=True)
            acao.click()
            modal = pag.get_by_role("dialog")
            expect(modal.get_by_text("precisa cadastrar o certificado", exact=False)).to_be_visible()
            expect(modal.locator('[data-enviar]')).to_be_hidden()
            modal.get_by_role("button", name="Fechar").click()
            cert, _ = certificado_teste()
            admin.put("/api/config/certificado", json=cert, headers=H).raise_for_status()

            acao.click()
            expect(modal.get_by_text("Fora do envio (1)")).to_be_visible()
            expect(modal.locator(".pecas-lote li a")).to_have_count(4)
            expect(modal.locator(f'[data-tipo="{ids[0]}"]')).to_have_value("alvara")
            expect(modal.locator(f'[data-tipo="{ids[1]}"]')).to_have_value("cancelamento_audiencia")
            modal.get_by_role("button", name="Fechar", exact=True).click()
            assert db.um("SELECT COUNT(*) AS n FROM protocolos_projudi")["n"] == 0
            acao.click()
            modal.locator(f'[data-tipo="{ids[1]}"]').select_option("manifestacao")
            # Pedido de urgência: desmarcado por padrão em cada processo.
            expect(modal.locator("[data-urgente]")).to_have_count(3)
            for caixa in modal.locator("[data-urgente]").all():
                expect(caixa).not_to_be_checked()
            modal.get_by_label(f"Pedido de urgência em {casos[1].numero}").check()
            if os.environ.get("VIAJUD_CAPTURA"):
                modal.screenshot(path=os.environ["VIAJUD_CAPTURA"])
            casos[1].lidas_parciais = {1}
            db.executar("UPDATE processos SET versao=versao+1 WHERE id=?", (ids[2],))
            with pag.expect_response(lambda r: urlsplit(r.url).path == LOTE) as resposta:
                modal.get_by_role("button", name="Assinar e protocolar 3 processos").click()
            assert resposta.value.status == 202
            resultado = resposta.value.json()
            assert resultado["enfileirados"] == ids[:2] and [i["id"] for i in resultado["recusados"]] == ids[2:3]
            expect(modal.get_by_text("A intimação ou a versão da peça mudou", exact=False)).to_be_visible()
            modal.get_by_role("button", name="Fechar").click()
            pedido = resposta.value.request.post_data_json
            assert [i["urgente"] for i in pedido["itens"]] == [False, True, False]
            assert equipe.post(LOTE, json={**pedido, "itens": pedido["itens"] * 2}, headers=H).status_code == 400
            for pid, caso in zip(ids[:2], casos):
                d = aguardar(equipe, f"/api/processos/{pid}")
                assert d["protocolo"] == caso.recibo, (d.get("mensagem"), d.get("protocolos"))
                assert caso.aberturas == caso.conclusoes == 1
            assert casos[0].tipos == [protocolo.TIPOS["alvara"]] * 2
            assert casos[1].tipos == [protocolo.TIPOS["manifestacao"]]
            assert casos[0].urgencias == ["0"] and casos[1].urgencias == ["1"]
            assert all(c.selecoes == [["1", "2"]] for c in casos[:2])
            assert not any(c.aberturas or c.conclusoes for c in casos[2:])
            pag.reload()
            expect(pag.locator(f'tr[data-id="{ids[2]}"]').first).to_be_visible()
            fila = {i["id"] for i in equipe.get("/api/fila?sistema=projudi").json()["itens"]}
            for pid in ids[:2]:
                # Intimação cumprida (petição protocolada) sai da lista, com todas as linhas do processo.
                expect(pag.locator(f'tr[data-id="{pid}"]')).to_have_count(0)
                assert pid not in fila
            repetido = equipe.post(LOTE, json=pedido, headers=H).json()
            assert not repetido["enfileirados"] and len(repetido["recusados"]) == 3
            assert db.um("SELECT COUNT(*) AS n FROM protocolos_projudi")["n"] == 2
            navegador.close()
    finally:
        nav.executar("sair")
    print("Lote Projudi: seleção, confirmação, alteração de versão, tipos, PDFs e recibos por processo verificados.")


if __name__ == "__main__":
    main_teste()
