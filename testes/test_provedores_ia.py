"""Conexões da equipe, autenticação por dispositivo e análise com transportes locais."""
import asyncio
import base64
import io
import json
import os
import stat
import threading
import time
from functools import partial
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright
from pypdf import PdfWriter

from test_acoes_fila import pagina
from test_protocolo_projudi import DADOS, H, RAIZ, db, main, pipeline
from app import analise, aprendizado, codex, cripto, modelos_ia, openai_ia

CHAVE = "sk-proj-ficticia-apenas-para-teste"
MODELO = "modelo-ficticio"
NUMERO = "0000001-00.2026.8.16.0001"


def post(c, caminho, dados=None):
    return c.post(caminho, json=dados or {}, headers=H)


def criar_clientes():
    db.iniciar()
    adm, outro, leitor = (TestClient(main.app) for _ in range(3))
    post(adm, "/api/setup", {"login": "adm", "nome": "Adm", "senha": "testes"}).raise_for_status()
    for c, nome, permissao in [(outro, "Outro", True), (leitor, "Leitor", False)]:
        dados = {"login": nome.lower(), "nome": nome, "senha": "testes", "admin": permissao}
        post(adm, "/api/usuarios", dados).raise_for_status()
        post(c, "/api/login", dados).raise_for_status()
    pipeline.gravar_lista("projudi", [{"numero": NUMERO, "intimacoes": [{"evento": "Teste"}]}], [], "ok")
    return adm, outro, leitor


def esperar(adm, fase):
    for _ in range(150):
        d = adm.get("/api/ia/codex").json()
        if d["fase"] == fase:
            return d
        time.sleep(.03)
    raise AssertionError(f"Fase esperada {fase}, recebida {d['fase']}")


def testar_credenciais(adm, leitor):
    assert leitor.get("/api/ia/codex").status_code == 403
    for endpoint in ("codex/conectar", "codex/cancelar", "codex/desconectar", "codex/testar", "openai/testar"):
        assert post(leitor, "/api/ia/" + endpoint).status_code == 403
    assert leitor.put("/api/ia/openai", headers=H, json={}).status_code == 403
    assert post(adm, "/api/config", {"provedor_ia": "openai"}).status_code == 400
    assert post(adm, "/api/config", {"provedor_ia": "inválido"}).status_code == 400
    assert adm.put("/api/ia/openai", headers=H, json={"modelo": MODELO}).status_code == 400
    assert not post(adm, "/api/ia/openai/testar").json()["ok"]
    adm.put("/api/ia/openai", headers=H, json={"chave": CHAVE, "modelo": MODELO}).raise_for_status()
    assert CHAVE != db.cfg_ler("openai_api_key") and cripto.segredo_ler("openai_api_key") == CHAVE
    adm.put("/api/ia/openai", headers=H, json={"chave": "", "modelo": MODELO}).raise_for_status()
    assert cripto.segredo_ler("openai_api_key") == CHAVE
    assert adm.put("/api/ia/openai", headers=H, json={"chave": "nova-chave", "modelo": "com espaço"}).status_code == 400
    assert cripto.segredo_ler("openai_api_key") == CHAVE
    assert CHAVE not in adm.get("/api/config").text and CHAVE not in leitor.get("/api/config").text
    assert adm.get("/api/config").json()["config"]["provedor_ia"] == "claude"


def testar_device(adm, outro):
    assert post(adm, "/api/config", {"provedor_ia": "codex"}).status_code == 400
    t = post(adm, "/api/ia/codex/conectar").json()["tentativa"]
    d = esperar(adm, "aguardando")
    assert d["codigo"] == "COD-FICTICIO" and d["endereco"] == codex.ENDERECO_DEVICE
    assert post(adm, "/api/ia/codex/conectar").json()["tentativa"] == t
    assert "codigo" not in outro.get("/api/ia/codex").json() and "codigo" not in adm.get("/api/config").json()["codex"]
    assert post(outro, "/api/ia/codex/conectar").json()["fase"] == "ocupado"
    assert post(outro, "/api/ia/codex/cancelar", {"tentativa": t}).status_code == 409
    assert post(adm, "/api/ia/codex/cancelar", {"tentativa": t}).json()["fase"] == "cancelado"
    with patch.object(codex, "DURACAO_LOGIN", .25):
        post(adm, "/api/ia/codex/conectar").raise_for_status()
        assert "codigo" not in esperar(adm, "expirado")
    post(adm, "/api/ia/codex/conectar").raise_for_status()
    esperar(adm, "aguardando")
    (codex.PERFIL / "autorizar-teste").touch()
    assert esperar(adm, "conectado")["conectado"]
    if os.name != "nt":   # no Windows o chmod só liga ou desliga o "somente leitura"
        assert stat.S_IMODE((codex.PERFIL / "auth.json").stat().st_mode) == 0o600
    assert post(adm, "/api/ia/codex/testar").json()["ok"]
    assert adm.get("/api/config").json()["config"]["provedor_ia"] == "claude"


class Respostas:
    def __init__(self):
        self.status = 200
        self.analises = 0
        self.esforco = None

    def __call__(self, req):
        assert req.headers["Authorization"] == "Bearer " + CHAVE
        if str(req.url) == modelos_ia.MODELOS_OPENAI:
            return httpx.Response(200, json={"data": [{"id": i} for i in (
                MODELO, "modelo-a", "text-embedding-ficticio", "gpt-realtime-ficticio")]})
        assert str(req.url) == openai_ia.RESPOSTAS
        p = json.loads(req.content)
        assert p["model"] == MODELO and p["store"] is False
        assert p.get("reasoning") == ({"effort": self.esforco} if self.esforco else None), p.get("reasoning")
        if self.status != 200:
            return httpx.Response(self.status, json={"error": {"message": "Dado privado " + CHAVE}})
        conteudo = p["input"][0]["content"]
        texto = conteudo[0]["text"]
        if "text" in p:
            self.analises += 1
            formato = p["text"]["format"]
            assert formato["strict"] and formato["type"] == "json_schema"
            def verificar(no):
                if no.get("type") == "object":
                    assert no["additionalProperties"] is False and set(no["required"]) == set(no["properties"])
                    for valor in no["properties"].values():
                        verificar(valor)
                for x in no.get("anyOf", []):
                    verificar(x)
                if no.get("items"):
                    verificar(no["items"])
            verificar(formato["schema"])
            assert "PACOTE FICTÍCIO" in texto and "TEXTO FORA DO LIMITE" in texto and "Modelo do escritório" in texto
            assert conteudo[1]["type"] == "input_file" and conteudo[1]["file_data"].startswith("data:application/pdf;base64,")
            assert "stj.jus.br" in p["tools"][0]["filters"]["allowed_domains"]
            peca = "@ENDERECAMENTO: Ao Juízo de Direito\n@AUTOS: " + NUMERO + "\n@PREAMBULO: A parte requer ciência.\n"
            if self.analises == 1:
                # A correção desta análise precisa continuar na mesma conexão.
                db.cfg_gravar("provedor_ia", "codex")
                db.cfg_gravar("openai_modelo", "outro-modelo")
                peca += "{{VALOR_PENDENTE}}"
            else:
                assert "Resposta a corrigir" in texto and "marcadores sem valor" in texto
            saida = json.dumps({"gerar_peca": True, "peca": peca, "numero": NUMERO, "providencia": "Conferir",
                                "justificativa": "Teste", "ato_pendente": "Teste", "prazo": {}, "calculo": None})
        else:
            assert texto == "Responda apenas OK." and "tools" not in p and len(conteudo) == 1
            saida = "OK"
        return httpx.Response(200, json={"status": "completed", "output": [
            {"type": "message", "content": [{"type": "output_text", "text": saida}]}]})


def testar_analises(adm, respostas):
    assert post(adm, "/api/ia/openai/testar").json()["ok"]
    for s in (401, 403, 404, 429, 500):
        respostas.status = s
        r = post(adm, "/api/ia/openai/testar").json()
        assert not r["ok"] and str(s) in r["erro"] and CHAVE not in r["erro"]
    respostas.status = 200
    post(adm, "/api/config", {"provedor_ia": "openai", "max_chars_documento": "50", "pesquisa_web": "1"}).raise_for_status()
    processo = pipeline.listar_fila("projudi")[0]
    pasta = Path(DADOS.name) / "trabalho" / "processo"
    pdf = io.BytesIO()
    escritor = PdfWriter()
    escritor.add_blank_page(100, 100)
    escritor.write(pdf)
    analise.salvar_pacote({"numero": NUMERO, "sistema": "projudi", "cabecalho": "PACOTE FICTÍCIO", "documentos": [
        {"ref": "mov.1", "texto": "a" * 90 + " TEXTO FORA DO LIMITE"},
        {"ref": "mov.2", "b64": base64.b64encode(pdf.getvalue()).decode()},
        {"ref": "mov.3", "texto": "Aguarde-se o SISBAJUD."}]}, pasta)
    pid = processo["id"]
    db.executar("UPDATE processos SET pasta=? WHERE id=?", (str(pasta), pid))
    pipeline._analisar({"id": pid})
    r = adm.get(f"/api/processos/{pid}").json()
    assert r["status"] == "concluido" and respostas.analises == 2
    assert r["resultado"]["_provedor"] == "openai" and "calculo" not in r["resultado"]
    assert {"peca_docx", "relatorio"} <= {a["tipo"] for a in r["arquivos"]}
    pipeline._analisar({"id": pid, "adendo": "AJUSTE DO TESTE"})
    r = adm.get(f"/api/processos/{pid}").json()
    assert r["status"] == "concluido" and r["resultado"]["_provedor"] == "codex" and r["versao"] == 2
    assert r["resultado"]["depende_do_cliente"] and "peca_docx" in {a["tipo"] for a in r["arquivos"]}
    db.cfg_gravar("openai_modelo", MODELO)


def testar_redacao():
    pasta = Path(DADOS.name) / "trabalho" / "processo"
    modelo = aprendizado.modelo_de_rotina("Pedir busca de endereço")
    assert modelo and modelo.stem == "peticao-busca-endereco"
    pedido = "Redigir apelação enfrentando a sentença e os dois fundamentos da extinção."
    assert aprendizado.modelo_de_rotina(pedido) is None
    assert aprendizado.modelo_de_rotina("Busca de endereço e cálculos atualizados") is None
    for instrucao, escolhido in [("Pedir busca de endereço", modelo), (pedido, None)]:
        analise.escrever_tarefa(pasta, NUMERO, "projudi", instrucao)
        guia, texto, _ = openai_ia._contexto(pasta, None, None, escolhido)
        assert "Releitura obrigatória antes de redigir" in texto and instrucao in texto
        assert "Enfrente cada fundamento" in guia and "Aguarde-se o SISBAJUD." in texto
        assert "Requer o auxílio deste Juízo" in texto and "TEXTO FORA DO LIMITE" in texto
        assert texto.count("## Modelo do escritório") == (1 if escolhido else len(list((RAIZ / "motor/modelos").glob("*.md"))))

    sem = {"gerar_peca": False, "peca": "", "motivo_sem_peca": "Ato de mera ciência.",
           "situacao_sem_peca": "mera_ciencia", "depende_do_cliente": False}
    assert pipeline._conferir_entrega(sem, "", False) is None
    assert pipeline._conferir_entrega({**sem, "motivo_sem_peca": "O ato dá ciência da extinção por falta de documentos."}, "", False) is None
    assert pipeline._conferir_entrega(sem, pedido, False)
    assert pipeline._conferir_entrega(sem, "", True)
    assert pipeline._conferir_entrega({**sem, "depende_do_cliente": True}, "", False)
    for motivo in ("Faltam documentos.", "Aguardar autorização do cliente."):
        assert pipeline._conferir_entrega({**sem, "situacao_sem_peca": "sem_medida_cabivel",
                                           "motivo_sem_peca": motivo}, "", False)
    dispensa = {**sem, "motivo_sem_peca": "Somente analisar", "situacao_sem_peca": "dispensa_expressa"}
    assert pipeline._conferir_entrega(dispensa, "Somente analisar esta intimação.", False) is None
    assert pipeline._conferir_entrega(dispensa, pedido, False)
    assert pipeline._conferir_entrega({**dispensa, "motivo_sem_peca": "Apresentar apelação"}, "Apresentar apelação", False)
    for peca in ("", "  ", "Aguardo a autorização do cliente.", "@AUTOS: 123"):
        assert pipeline._conferir_entrega({"gerar_peca": True, "peca": peca}, pedido, False)


def testar_cancelamento():
    iniciado = threading.Event()
    interrompido = threading.Event()
    async def aguardar(*args):
        iniciado.set()
        await asyncio.Event().wait()
    def rodar():
        try:
            analise.analisar("", Path(DADOS.name), "cancelamento-teste", provedor="openai", modelo=MODELO)
        except analise.Cancelado:
            interrompido.set()
    with patch.object(openai_ia, "analisar", aguardar):
        t = threading.Thread(target=rodar, daemon=True)
        t.start()
        assert iniciado.wait(3) and analise.cancelar("cancelamento-teste")
        t.join(3)
        assert interrompido.is_set()


def testar_regra_gerada_pelos_provedores():
    """aprendizado.gerar no Codex e na OpenAI API: o esquema da regra, as instruções do escritório e o texto da IA."""
    guia = Path(DADOS.name) / "guia-regra.md"
    for provedor, funcao in (("codex", "_executar_codex"), ("openai", "_executar_api")):
        chamadas = []

        async def responder(instrucoes, texto, pdfs, esquema, modelo, web):
            chamadas.append((instrucoes, texto, esquema, web))
            return json.dumps({"regras": [{"texto": f"Texto completo redigido pelo {provedor}.", "escopo": "Recursos"}],
                               "substituidas": [999999], "resumo": "ok"})

        db.cfg_gravar("provedor_ia", provedor)
        with patch.object(aprendizado, "CLAUDE_MD", guia), patch.object(openai_ia, funcao, responder):
            aprendizado.montar_claude_md()
            r = aprendizado.gerar("recorrer sempre que houver sucumbência", None, "Teste")
        instrucoes, texto, esquema, web = chamadas[0]
        assert "ASSISTENTE JURÍDICO" in instrucoes and aprendizado.MARCA_GERACAO in texto and not web
        assert "recorrer sempre que houver sucumbência" in texto and esquema["required"] == ["regras", "substituidas", "resumo"]
        assert r["regras"][0]["texto"] == f"Texto completo redigido pelo {provedor}." and r["regras"][0]["escopo"] == "Recursos"
        assert r["substituidas"] == []                    # id inexistente: nada é desativado
        aprendizado.excluir(r["regras"][0]["id"])
    db.cfg_gravar("provedor_ia", "claude")


def testar_releitura_em_ajustes():
    pid = pipeline.listar_fila("projudi")[0]["id"]
    guia = Path(DADOS.name) / "guia-teste.md"
    chamadas = []
    def responder(prompt, pasta, chave, sessao=None, escolha=None):
        chamadas.append((sessao, prompt))
        ajuste = "AJUSTE PEDIDO PELO USUÁRIO" in prompt
        return {"session_id": "sessao-teste", "structured_output": {
            "gerar_peca": False, "peca": "", "depende_do_cliente": False,
            "situacao_sem_peca": "dispensa_expressa" if ajuste else "mera_ciencia",
            "motivo_sem_peca": "Somente analisar" if ajuste else "Ciência da baixa definitiva."}}

    db.cfg_gravar("provedor_ia", "claude")
    with patch.object(aprendizado, "CLAUDE_MD", guia), patch.object(pipeline, "CLAUDE_MD", guia), \
         patch.object(analise, "rodar_claude", responder):
        aprendizado.montar_claude_md()
        pipeline._analisar({"id": pid})
        pipeline._analisar({"id": pid, "adendo": "Somente analisar"})
        regra = "Usar a redação específica de teste para esta rotina."
        aprendizado.criar(regra, "Geral", None)
        pipeline._analisar({"id": pid, "adendo": "Somente analisar"})
    assert [sessao for sessao, _ in chamadas] == [None, "sessao-teste", None]
    assert regra in chamadas[-1][1] and "VERSÃO ANTERIOR" in chamadas[-1][1]


def testar_modelos(adm, leitor, respostas):
    for p in ("claude", "codex", "openai"):
        assert leitor.get(f"/api/ia/modelos/{p}").status_code == 403
    claude = {m["id"]: m for m in adm.get("/api/ia/modelos/claude").json()["modelos"]}
    assert {"fable", "opus", "sonnet", "haiku", "claude-opus-5-5", "claude-fable-5-2"} <= set(claude)
    assert claude["claude-haiku-4-5"]["esforcos"] == [] and "xhigh" not in claude["claude-opus-4-6"]["esforcos"]
    codex_ = adm.get("/api/ia/modelos/codex?atualizar=1").json()
    assert [m["id"] for m in codex_["modelos"]] == ["modelo-a", "modelo-b"], codex_
    assert codex_["modelos"][0]["esforcos"] == ["low", "medium", "high", "max", "ultra"]
    assert codex_["modelos"][0]["esforco_padrao"] == "medium"
    openai_ = {m["id"]: m for m in adm.get("/api/ia/modelos/openai").json()["modelos"]}
    assert set(openai_) == {MODELO, "modelo-a"}, openai_                      # sem embeddings nem áudio
    assert openai_["modelo-a"]["esforcos"] == ["low", "medium", "high", "max"]   # "ultra" é só do Codex
    assert openai_[MODELO]["esforcos"] == ["low", "medium", "high"]

    for dados in ({"claude_esforco": "turbo"}, {"claude_modelo": "claude-haiku-4-5", "claude_esforco": "high"},
                  {"claude_modelo": "claude-opus-4-6", "claude_esforco": "xhigh"}, {"codex_esforco": "x"}):
        assert post(adm, "/api/config", dados).status_code == 400, dados
    post(adm, "/api/config", {"claude_modelo": "claude-opus-5-5", "claude_esforco": "max"}).raise_for_status()
    assert db.cfg_ler("claude_esforco") == "max"
    post(adm, "/api/config", {"claude_modelo": "opus", "claude_esforco": ""}).raise_for_status()

    post(adm, "/api/config", {"codex_modelo": "modelo-a", "codex_esforco": "high"}).raise_for_status()
    assert post(adm, "/api/ia/codex/testar").json()["ok"]
    args = json.loads((codex.PERFIL.parent / "codex-ultimos-args.json").read_text())
    assert 'model_reasoning_effort="high"' in args and args[args.index("--model") + 1] == "modelo-a", args
    post(adm, "/api/config", {"codex_modelo": "", "codex_esforco": ""}).raise_for_status()
    assert post(adm, "/api/ia/codex/testar").json()["ok"]
    args = json.loads((codex.PERFIL.parent / "codex-ultimos-args.json").read_text())
    assert not any("model_reasoning_effort" in a for a in args) and "--model" not in args, args

    assert adm.put("/api/ia/openai", headers=H, json={"modelo": MODELO, "esforco": "turbo"}).status_code == 400
    adm.put("/api/ia/openai", headers=H, json={"modelo": MODELO, "esforco": "high"}).raise_for_status()
    respostas.esforco = "high"
    assert post(adm, "/api/ia/openai/testar").json()["ok"]
    adm.put("/api/ia/openai", headers=H, json={"modelo": MODELO, "esforco": ""}).raise_for_status()
    respostas.esforco = None


def testar_interface(adm, leitor):
    post(adm, "/api/ia/codex/desconectar").raise_for_status()
    (codex.PERFIL / "autorizar-teste").unlink()
    post(adm, "/api/config", {"provedor_ia": "claude"}).raise_for_status()
    post(adm, "/api/config/segredos", {"limpar": ["openai_api_key"]}).raise_for_status()
    with sync_playwright() as pw:
        erros = []
        browser = pw.chromium.launch()
        pag = pagina(browser, adm, erros)
        pag.get_by_role("link", name="Configurações", exact=True).click()
        pag.locator("#submenu-configuracoes").get_by_role("link", name="Inteligência artificial").click()
        expect(pag.locator("#ia-em-uso")).to_have_text("Claude")
        claude = pag.locator('[data-provedor="claude"]')
        modelo, inteligencia = claude.get_by_role("combobox", name="Modelo", exact=True), claude.get_by_role("combobox", name="Inteligência (esforço de raciocínio)")
        # Escolha automática do modelo ligada por padrão: o modelo fixo só aparece ao desligá-la.
        automatica = claude.get_by_role("checkbox", name="Escolha automática do modelo (recomendado)")
        expect(automatica).to_be_checked()
        expect(modelo).to_be_hidden()
        automatica.uncheck()
        expect(modelo).to_have_value("opus")
        modelo.select_option("claude-haiku-4-5")
        expect(inteligencia).to_be_disabled()
        modelo.select_option("claude-opus-5-5")
        expect(inteligencia.locator("option").first).to_have_text("Padrão do modelo (Médio)")
        inteligencia.select_option("xhigh")
        claude.get_by_role("button", name="Salvar configuração").click()
        for _ in range(100):
            if db.cfg_ler("claude_esforco") == "xhigh":
                break
            time.sleep(.05)
        assert db.cfg_ler("claude_modelo") == "claude-opus-5-5" and db.cfg_ler("claude_esforco") == "xhigh"
        assert db.cfg_ler("claude_roteamento") == "0"
        modelo.select_option("__outro__")
        claude.get_by_label("Identificador do modelo").fill("claude-modelo-novo")
        expect(inteligencia.locator("option")).to_have_count(6)          # padrão + os cinco níveis
        pag.get_by_role("tab", name="Codex CLI").click()
        codex_painel = pag.locator('[data-provedor="codex"]')
        expect(codex_painel.get_by_role("combobox", name="Modelo", exact=True).locator("option")).to_have_count(4)   # padrão, A, B, outro
        codex_painel.get_by_role("combobox", name="Modelo", exact=True).select_option("modelo-b")
        expect(codex_painel.get_by_role("combobox", name="Inteligência (esforço de raciocínio)").locator("option")).to_have_text(
            ["Padrão do modelo (Baixo)", "Baixo", "Alto"])
        codex_painel.get_by_role("combobox", name="Modelo", exact=True).select_option("")
        pag.get_by_role("tab", name="OpenAI API").click()
        chave = pag.get_by_label("Chave da OpenAI API")
        expect(chave).to_have_attribute("type", "password")
        chave.fill(CHAVE)
        pag.get_by_role("tab", name="Codex CLI").click()
        pag.get_by_role("button", name="Gerar código de dispositivo").click()
        expect(pag.locator("#codigo-device")).to_have_text("COD-FICTICIO")
        expect(pag.get_by_role("link", name="Abrir página da OpenAI")).to_have_attribute("href", codex.ENDERECO_DEVICE)
        pag.get_by_role("button", name="Copiar código").click()
        assert pag.evaluate("navigator.clipboard.readText()") == "COD-FICTICIO"
        pag.get_by_role("tab", name="OpenAI API").click()
        expect(chave).to_have_value(CHAVE)
        pag.get_by_role("button", name="Salvar conexão").click()
        expect(chave).to_have_value("")
        pag.get_by_role("button", name="Testar conexão").click()
        expect(pag.get_by_text("Conexão verificada. O modelo respondeu ao teste.")).to_be_visible()
        pag.get_by_role("button", name="Usar nas análises").click()
        expect(pag.locator("#ia-em-uso")).to_have_text("OpenAI API")
        pag.get_by_role("tab", name="Codex CLI").click()
        assert pag.url.endswith("#configuracoes/ia/codex")
        pag.reload()
        expect(pag.locator("#codigo-device")).to_be_visible()
        pag.get_by_role("button", name="Cancelar", exact=True).click()
        expect(pag.locator("#codigo-device")).to_have_count(0)
        pag.get_by_role("button", name="Gerar código de dispositivo").click()
        expect(pag.locator("#codigo-device")).to_be_visible()
        (codex.PERFIL / "autorizar-teste").touch()
        expect(pag.get_by_text("Conta conectada", exact=True)).to_be_visible()
        pag.get_by_role("button", name="Usar nas análises").click()
        expect(pag.locator("#ia-em-uso")).to_have_text("Codex CLI")
        pag.set_viewport_size({"width": 320, "height": 740})
        for nome in ("Claude", "Codex CLI", "OpenAI API"):
            pag.get_by_role("tab", name=nome, exact=True).click()
            assert pag.evaluate("document.documentElement.scrollWidth <= innerWidth"), nome
        pag.get_by_role("button", name="Remover chave").click()
        pag.get_by_role("dialog").get_by_role("button", name="Remover chave").click()
        expect(pag.get_by_text("Sem chave cadastrada", exact=True)).to_be_visible()
        pag.get_by_role("tab", name="Codex CLI").click()
        pag.get_by_role("button", name="Desconectar conta").click()
        pag.get_by_role("dialog").get_by_role("button", name="Desconectar conta").click()
        expect(pag.locator("#status-codex")).to_have_text("Conta desconectada")
        assert not codex.disponibilidade()["conectado"] and not cripto.segredo_definido("openai_api_key")

        usuario = pagina(browser, leitor, erros)
        usuario.get_by_role("link", name="Configurações", exact=True).click()
        usuario.locator("#submenu-configuracoes").get_by_role("link", name="Inteligência artificial").click()
        expect(usuario.locator("#ia-em-uso")).to_have_text("Codex CLI")
        expect(usuario.get_by_role("button", name="Gerar código de dispositivo")).to_have_count(0)
        usuario.get_by_role("tab", name="OpenAI API").click()
        expect(usuario.get_by_label("Chave da OpenAI API")).to_have_count(0)
        assert not erros, erros
        browser.close()


if __name__ == "__main__":
    admin, colega, membro = criar_clientes()
    respostas = Respostas()
    cliente_http = partial(httpx.AsyncClient, transport=httpx.MockTransport(respostas))
    with patch.object(codex, "executavel", return_value=str(RAIZ / "testes" / "codex_falso.py")), \
         patch.object(openai_ia.httpx, "AsyncClient", cliente_http), \
         patch.dict(os.environ, {"OPENAI_API_KEY": "ambiental-ficticia", "CODEX_API_KEY": "ambiental-ficticia"}):
        testar_credenciais(admin, membro)
        testar_device(admin, colega)
        testar_analises(admin, respostas)
        testar_modelos(admin, membro, respostas)
        testar_redacao()
        testar_releitura_em_ajustes()
        testar_regra_gerada_pelos_provedores()
        testar_cancelamento()
        testar_interface(admin, membro)
    print("Codex, OpenAI API, permissões, análise, correção, ajuste, cancelamento e navegação verificados.")
