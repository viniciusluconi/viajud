"""Virada do dia de Brasília no serviço, no histórico e na interface, com o navegador em outros fusos."""
import os
import io
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import urlsplit

from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
ANTES = "2026-01-01 02:59:59"
DEPOIS = "2026-01-01T03:00:00Z"


def main_teste():
    with TemporaryDirectory() as tmp:
        os.environ["VIAJUD_DADOS"] = tmp
        from app import analise, cripto, db, gerador, horario, main, pipeline
        db.iniciar()
        local = horario.instante(ANTES).astimezone(horario.BRASIL)
        assert horario.iso_local(ANTES) == "2025-12-31T23:59:59-03:00"
        assert horario.iso_local("2025-12-31T23:59:59-03:00") == local.isoformat()
        assert horario.iso_local(DEPOIS) == "2026-01-01T00:00:00-03:00"
        assert horario.iso_local("2026-01-01") == "2026-01-01"
        with patch.object(horario, "agora", return_value=local):
            assert analise.hoje() == local.date()
            assert gerador.data_extenso() == "31 de dezembro de 2025"
            assert gerador.pasta_do_dia().name == "2025-12-31"
        pac = {"coletado_em": ANTES, "sistema": "projudi"}
        salvo = analise.salvar_pacote(pac, Path(tmp)/"exportacao")
        assert salvo["coletado_em"] == local.isoformat()
        assert "31/12/2025 às 23:59:59 (UTC−03:00)" in (Path(tmp)/"exportacao/pacote.md").read_text()
        c = TestClient(main.app)
        c.post("/api/setup", json=dict(login="teste", nome="Teste", senha="123456"), headers={"X-VIAJUD":"1"}).raise_for_status()
        for chave in ("projudi_usuario", "projudi_senha"):
            cripto.segredo_gravar(chave, "teste")
        pipeline.gravar_lista("projudi", [{"numero":"0000001-00.2025.8.16.0001",
                               "intimacoes":[{"final_prazo":"01/01/2026 23:59:59"}]}], [], "ok")
        db.executar("UPDATE listas SET atualizado_em=?", (ANTES,))
        fila = c.get("/api/fila?sistema=projudi").json()
        assert fila["listas"]["projudi"]["atualizado_em"] == local.isoformat()
        assert fila["itens"][0]["intimacoes"][0]["final_prazo"] == "01/01/2026 23:59:59"
        caminho = "2025-12-31/Pacotes/Pacote antigo.md"
        antigo = main.SAIDA / caminho
        antigo.parent.mkdir(parents=True, exist_ok=True)
        texto_antigo = "# Pacote do processo 1\n\n- Sistema: eproc\n- Coletado em: 2026-01-01T02:59:59Z (navegador do servidor, sem IA)\n"
        antigo.write_text(texto_antigo)
        arquivos = [{"nome": antigo.name, "tipo": "pacote", "caminho": caminho}]
        pid = fila["itens"][0]["id"]
        db.executar("UPDATE processos SET arquivos=? WHERE id=?", (db.json_texto(arquivos), pid))
        consulta = c.get("/api/arquivos/" + caminho)
        assert "31/12/2025 às 23:59:59" in consulta.text and antigo.read_text() == texto_antigo
        zipado = c.post("/api/zip", json={"ids":[pid]}, headers={"X-VIAJUD":"1"})
        assert zipfile.ZipFile(io.BytesIO(zipado.content)).read(antigo.name) == consulta.content

        def servir(route):
            req = route.request
            url = urlsplit(req.url)
            if url.hostname != "aplicativo.test":
                return route.abort()
            r = c.get(url.path, params=url.query)
            route.fulfill(status=r.status_code, content_type=r.headers.get("content-type"), body=r.content)

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                for fuso in ("Pacific/Honolulu", "Asia/Tokyo"):
                    pag = browser.new_page(timezone_id=fuso)
                    pag.clock.set_fixed_time(datetime(2026, 1, 1, 2, 59, 59, tzinfo=timezone.utc))
                    pag.route("**/*", servir)
                    pag.goto("https://aplicativo.test/#intimacoes")
                    expect(pag.locator("#estado-lista")).to_contain_text("hoje às 23:59")
                    assert pag.evaluate("quando('2026-01-01T01:05:00Z')") == "hoje às 22:05"
                    assert pag.evaluate("diasAte(dataBR('01/01/2026'))") == 1
                    assert pag.evaluate("dataISOparaBR('2026-01-01T02:00:00Z')") == "31/12/2025"
                    pag.goto("https://aplicativo.test/#calculos")
                    expect(pag.locator('[data-c="data_calculo"]')).to_have_value("2025-12-31")
                    pag.clock.set_fixed_time(datetime(2026, 1, 1, 3, tzinfo=timezone.utc))
                    assert pag.evaluate("quando('2026-01-01 02:59:59')") == "31/12/2025 às 23:59"
                    assert pag.evaluate("quando('2026-01-01T00:00:00-03:00')") == "hoje às 00:00"
                    assert pag.evaluate("diasAte(dataBR('01/01/2026'))") == 0
                    pag.close()
            finally:
                browser.close()
    print("Horário de Brasília confirmado na API, filas, peças, pacotes e cálculos, antes e depois da meia-noite.")


if __name__ == "__main__":
    main_teste()
