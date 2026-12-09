"""Ações individuais e atribuição de intimações com sessões independentes e banco temporário."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile

from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

from test_protocolo_projudi import DADOS, H, certificado_teste, db, gerar, main, pipeline

from app import cripto
from app.config import SISTEMAS


def post(cliente, url, dados):
    return cliente.post(url, json=dados, headers=H)


def testar_concorrencia(pid, equipe, colega, admin):
    url = f"/api/processos/{pid}"
    livre = {"responsavel_esperado": None}
    with ThreadPoolExecutor(max_workers=2) as executor:
        respostas = list(executor.map(lambda cliente: post(cliente, url + "/assumir", livre), [equipe, colega]))
    assert sorted(r.status_code for r in respostas) == [200, 400]
    dono, outro = (equipe, colega) if respostas[0].is_success else (colega, equipe)
    responsavel = dono.get("/api/estado-inicial").json()["usuario"]["id"]
    ocupado = {"responsavel_esperado": responsavel}
    assert post(dono, url + "/assumir", livre).is_success
    assert post(outro, url + "/assumir", ocupado).status_code == 400
    assert post(outro, url + "/liberar", ocupado).status_code == 400
    assert post(admin, url + "/assumir", livre).status_code == 400
    db.executar("UPDATE processos SET status='protocolando' WHERE id=?", (pid,))
    assert post(dono, url + "/liberar", ocupado).status_code == 400
    assert post(admin, url + "/assumir", ocupado).status_code == 400
    db.executar("UPDATE processos SET status='nova' WHERE id=?", (pid,))
    assert pipeline.carregar(pid)["bloqueado_por"] == responsavel
    assert post(dono, url + "/liberar", ocupado).is_success


def cadastrar_acessos():
    """O painel só lista os tribunais com acesso cadastrado; as telas de teste usam todos eles."""
    for sistema in SISTEMAS:
        cripto.segredo_gravar(f"{sistema}_usuario", "teste")
        cripto.segredo_gravar(f"{sistema}_senha", "teste")


def pagina(browser, cliente, erros, *, aguardar_fila=True):
    cadastrar_acessos()
    contexto = browser.new_context(permissions=["clipboard-read", "clipboard-write"])
    pag = contexto.new_page()

    def servir(route):
        req = route.request
        url = urlsplit(req.url)
        if url.hostname != "aplicativo.test":
            return route.abort()
        h = {k: v for k, v in req.headers.items() if k in ("x-viajud", "content-type")}
        r = cliente.request(req.method, url.path, params=url.query, headers=h, content=req.post_data_buffer)
        route.fulfill(status=r.status_code, content_type=r.headers.get("content-type"), body=r.content)

    pag.on("pageerror", lambda erro: erros.append(str(erro)))
    pag.route("**/*", servir)
    pag.goto("https://aplicativo.test/#intimacoes")      # o app abre na lista de intimações
    if aguardar_fila:
        expect(pag.locator("#tbody tr").first).to_be_visible()
    return pag


def linha(pag, pid):
    return pag.locator(f'#tbody tr[data-id="{pid}"]')




def botao(raiz, acao):
    """Botão de ação da linha ou da página. Se estiver no menu "Mais ações", abre o menu antes."""
    alvo = raiz.locator(f'[data-acao="{acao}"]')
    expect(alvo).to_have_count(1)
    if raiz.locator(f'[role=menu][hidden] [data-acao="{acao}"]').count():
        raiz.locator("[data-mais]").click()
    return alvo


def sem_acao(raiz, acao):
    expect(raiz.locator(f'[data-acao="{acao}"]')).to_have_count(0)


def conferir_coluna(pag):
    expect(pag.locator("#thead th").last).to_have_text("Ações")
    assert pag.locator("#tbody tr[data-id]").evaluate_all("""linhas => linhas.every(linha => {
      const numero = linha.querySelector('.proc-col a.numero-processo');
      const botoes = [...linha.querySelectorAll('td:last-child button')];
      return numero.textContent && numero.getAttribute('href') === '#processo/' + linha.dataset.id && botoes.every(b =>
        b.getAttribute('aria-label').includes(numero.textContent) && b.querySelector('[aria-hidden="true"]'));
    })""")
    # Os ícones usam o sprite Material Symbols (os ícones do Material Design 3) servido pelo aplicativo.
    pag.wait_for_function("""() => {
      const icones = [...document.querySelectorAll('#tbody tr[data-id] button .icone-mdi')].filter(i => !i.closest('[hidden]'));
      return icones.length && icones.every(i =>
        /\\/static\\/icones\\.svg[^#]*#.+/.test(i.querySelector('use')?.getAttribute('href')) && i.getBoundingClientRect().width > 0);
    }""")


def abrir_processo(pag, pid):
    linha(pag, pid).locator("a.numero-processo").click()
    expect(pag.locator("#pagina-processo #titulo-processo")).to_be_visible()
    return pag.locator("#pagina-processo")


def voltar(pag):
    pag.go_back()                      # Alt+← / voltar do navegador (a página não tem botão de voltar)
    expect(pag.locator("#tbody tr").first).to_be_visible()


def conferir_visualizador(pag, vis):
    """A peça abre no visualizador próprio, sobre a superfície surface-container-high do tema (Material 3) e com a
    página em 100% (tamanho real); o zoom muda pelos controles."""
    expect(vis.locator(".vis-pagina canvas")).to_have_count(1)
    expect(vis.locator(".vis-pagina .textLayer")).to_have_count(1)
    expect(pag.locator("iframe")).to_have_count(0)
    zoom = vis.get_by_label("Zoom", exact=True)
    expect(zoom).to_have_value("1")
    expect(vis.locator(".vis-paginacao")).to_have_text("Página 1 de 1")
    fundo, esperado = vis.locator(".vis-area").evaluate("""a => {
      const ref = document.createElement('div'); ref.style.background = 'var(--md-sys-color-surface-container-high)'; document.body.append(ref);
      const cor = getComputedStyle(ref).backgroundColor; ref.remove();
      return [getComputedStyle(a).backgroundColor, cor];
    }""")
    assert fundo == esperado, (fundo, esperado)
    largura = lambda: round(vis.locator(".vis-pagina").evaluate("p => p.getBoundingClientRect().width"))
    assert largura() == 266                 # página de teste com 200 pt: 200 × 96/72 px
    vis.get_by_role("button", name="Aumentar o zoom").click()
    expect(zoom).to_have_value("1.1")
    assert largura() == 293
    zoom.select_option("largura")
    pag.wait_for_function("() => document.querySelector('.vis-pagina').getBoundingClientRect().width > 293")
    vis.locator(".vis-area").focus()
    pag.keyboard.press("Control+0")
    expect(zoom).to_have_value("1")
    assert largura() == 266
    expect(vis.get_by_role("button", name="Próxima página")).to_be_disabled()


def main_teste():
    db.iniciar()
    admin, equipe, colega = (TestClient(main.app) for _ in range(3))
    post(admin, "/api/setup", {"login": "adm", "nome": "Admin", "senha": "testes"}).raise_for_status()
    for cliente, nome in [(equipe, "Equipe"), (colega, "Colega")]:
        dados = {"login": nome.lower(), "nome": nome, "senha": "testes"}
        post(admin, "/api/usuarios", dados).raise_for_status()
        post(cliente, "/api/login", dados).raise_for_status()
    cert, _ = certificado_teste()
    admin.put("/api/config/certificado", json=cert, headers=H).raise_for_status()
    casos = [{"numero": f"000000{n}-11.2025.8.16.0001",
              "intimacoes": [{"evento": "Despacho", "parte_juizo": "Parte de teste", "data_envio": "01/11/2026"}]}
             for n in range(1, 4)]
    pipeline.gravar_lista("projudi", casos, [], "ok")
    pipeline.gravar_lista("eproc", casos[:1], [], "ok")
    pronto, novo, terceiro = [p["id"] for p in pipeline.listar_fila("projudi")]
    eid = pipeline.listar_fila("eproc")[0]["id"]
    gerar(pronto, com_calculo=False)
    pasta = Path(DADOS.name) / "coleta"
    pasta.mkdir()
    (pasta / "pacote.md").write_text("Documentos de teste.", encoding="utf-8")
    res = {"gerar_peca": True, "providencia": "Requerer alvará", "mensagem_cliente": "Mensagem de teste",
           "regra_sugerida": "Regra de teste"}
    db.executar("UPDATE processos SET resultado=?, pasta=? WHERE id=?", (db.json_texto(res), str(pasta), pronto))
    testar_concorrencia(terceiro, equipe, colega, admin)
    post(colega, f"/api/processos/{terceiro}/assumir", {"responsavel_esperado": None}).raise_for_status()

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        erros = []
        pag = pagina(browser, equipe, erros)
        a, b, c = (linha(pag, pid) for pid in [pronto, novo, terceiro])
        conferir_coluna(pag)
        # Processo com outro usuário: sem ações para quem não é administrador, e o responsável aparece na coluna.
        expect(c.locator(".resp-col")).to_contain_text("Colega")
        expect(c.locator("[data-mais], [data-acao]")).to_have_count(0)
        # Ações em destaque conforme a situação; o menu não repete atalhos que só abrem o processo.
        expect(a.locator(".acao-principal")).to_have_text("Protocolar")
        expect(b.locator(".acao-principal")).to_have_text("Gerar peça")
        sem_acao(b, "protocolar")
        for acao in ("detalhes", "orientar", "ajustar", "regra", "arquivos"):
            expect(pag.locator(f'#tbody [data-acao="{acao}"], #tbody [data-linha="{acao}"]')).to_have_count(0)
        # Cadeado só com o ícone (lock e lock_open dos Material Symbols), fora do menu: aberto reserva, fechado libera, e o foco continua nele.
        cadeado = b.locator("[data-cadeado]")
        expect(cadeado).to_have_attribute("data-acao", "reservar")
        expect(cadeado).to_have_attribute("title", "Reservar para mim")
        expect(cadeado).to_have_text("")
        assert cadeado.locator(".icone-mdi").get_attribute("data-icone") == "cadeado-aberto"
        expect(pag.locator('#tbody .menu-acoes :is([data-acao="reservar"], [data-acao="liberar"])')).to_have_count(0)
        # O cadeado é sempre o primeiro botão e forma uma coluna; a linha sem cadeado (com outra pessoa) guarda o espaço.
        primeiros = pag.locator("#tbody tr[data-id] .acoes-linha > :first-child")
        assert primeiros.evaluate_all("els => els.length === 3 && els.every(e => e.matches('[data-cadeado], .cadeado-vago'))")
        assert len(set(primeiros.evaluate_all("els => els.map(e => Math.round(e.getBoundingClientRect().left))"))) == 1
        cadeado.focus()
        pag.keyboard.press("Enter")
        expect(b.locator(".resp-col")).to_contain_text("Você")
        expect(cadeado).to_have_attribute("data-acao", "liberar")
        expect(cadeado).to_have_attribute("title", "Liberar para a equipe")
        expect(cadeado).to_be_focused()
        assert cadeado.locator(".icone-mdi").get_attribute("data-icone") == "cadeado-fechado"

        # Página do processo: o número abre a página; o cadeado também fica no alto da página.
        proc = abrir_processo(pag, novo)
        assert pag.evaluate("location.hash") == f"#processo/{novo}"
        cadeado_pagina = proc.locator("#proc-cab [data-cadeado]")
        expect(proc.locator("#proc-cab .proc-acoes > :first-child")).to_have_attribute("data-cadeado", "")
        expect(cadeado_pagina).to_have_attribute("data-acao", "liberar")
        cadeado_pagina.click()
        expect(proc.locator(".proc-sub")).to_contain_text("Livre para a equipe")
        expect(cadeado_pagina).to_have_attribute("data-acao", "reservar")
        expect(cadeado_pagina).to_be_focused()
        voltar(pag)
        expect(b.locator("a.numero-processo")).to_be_focused()
        expect(b.locator(".resp-col")).not_to_contain_text("Você")

        # Página do processo com peça: análise, peça, ajuste, orientação, regra e protocolo pelo mesmo caminho.
        proc = abrir_processo(pag, pronto)
        expect(pag.get_by_role("tab", name="Peça")).to_have_attribute("aria-selected", "true")
        conferir_visualizador(pag, proc.locator(".visualizador"))
        expect(proc.locator('[data-rascunho="adendo"]')).to_be_visible()
        proc.locator('#orientacao-peca summary').click()
        expect(proc.locator('[data-rascunho="orientacao"]')).to_be_visible()
        proc.locator('#regra-peca summary').click()
        expect(proc.locator('[data-rascunho="regra"]')).to_have_value("Regra de teste")
        pag.get_by_role("tab", name="Análise").click()
        assert pag.evaluate("location.hash") == f"#processo/{pronto}/analise"
        expect(proc.locator(".providencia")).to_have_text("Requerer alvará")
        proc.get_by_role("button", name="Copiar mensagem").click()
        expect(pag.get_by_text("Mensagem copiada.", exact=True)).to_be_visible()
        assert pag.evaluate("navigator.clipboard.readText()") == res["mensagem_cliente"]
        atalho = proc.locator("#proc-cab .btn.primario")
        expect(atalho).to_have_text("Assinar e protocolar no Projudi")
        expect(proc.locator('#proc-cab [data-acao="protocolar"]')).to_have_count(1)
        atalho.click()
        previa = pag.get_by_role("dialog", name="Assinar e protocolar no Projudi")
        expect(previa.locator("[data-enviar]")).to_have_text("Assinar e protocolar 1 processo")
        previa.get_by_role("button", name="Fechar", exact=True).click()
        expect(atalho).to_be_focused()
        assert not db.todos("SELECT id FROM protocolos_projudi")
        voltar(pag)

        # Ações diretas da linha: copiar, baixar e protocolar.
        botao(a, "copiar").click()
        # O aviso da cópia anterior, na página do processo, pode ainda estar na tela.
        expect(pag.get_by_text("Mensagem copiada.", exact=True).last).to_be_visible()
        pag.evaluate("navigator.clipboard.writeText('')")
        pag.evaluate("Object.defineProperty(navigator, 'clipboard', { configurable: true, value: undefined })")
        botao(a, "copiar").click()
        expect(pag.get_by_text("Mensagem copiada.", exact=True).last).to_be_visible()
        pag.evaluate("delete navigator.clipboard")
        assert pag.evaluate("navigator.clipboard.readText()") == res["mensagem_cliente"]
        b.locator("[data-sel]").check()
        with pag.expect_download() as download:
            botao(a, "zip").click()
        with ZipFile(download.value.path()) as zipado:
            assert len(zipado.namelist()) == 1 and casos[0]["numero"] in zipado.namelist()[0]
        botao(a, "protocolar").click()
        modal = pag.get_by_role("dialog")
        expect(modal.locator("[data-enviar]")).to_have_text("Assinar e protocolar 1 processo")
        expect(modal.get_by_text(casos[0]["numero"], exact=True)).to_be_visible()
        modal.get_by_role("button", name="Fechar", exact=True).click()
        expect(b.locator("[data-sel]")).to_be_checked()

        # Lote: reservar e liberar.
        a.locator("[data-sel]").check()
        pag.locator("[data-lote=reservar]").click()
        expect(botao(a, "liberar")).to_be_visible()
        pag.keyboard.press("Escape")
        expect(botao(b, "liberar")).to_be_visible()
        pag.keyboard.press("Escape")
        a.locator("[data-sel]").check()
        pag.locator("[data-lote=liberar]").click()
        expect(botao(a, "reservar")).to_be_visible()
        pag.keyboard.press("Escape")
        expect(botao(b, "liberar")).to_be_visible()
        pag.keyboard.press("Escape")
        a.locator("[data-sel]").check()

        # Só baixar os autos: o processo entra na fila com a orientação salva e pode ser cancelado.
        post(equipe, f"/api/processos/{novo}/orientacao", {"texto": "Orientação salva."}).raise_for_status()
        botao(b, "coletar").click()
        expect(b.locator('.acao-principal[data-acao="cancelar"]')).to_be_visible()
        sem_acao(b, "liberar")
        assert pipeline.carregar(novo)["orientacao"] == "Orientação salva."
        assert pipeline.carregar(pronto)["status"] == "concluido"
        expect(a.locator("[data-sel]")).to_be_checked()
        botao(b, "cancelar").click()
        pag.get_by_role("dialog").get_by_role("button", name="Cancelar processamento").click()
        expect(botao(b, "liberar")).to_be_visible()
        pag.keyboard.press("Escape")
        # A lista reproduz a do tribunal: sem arquivar nem o seletor "Exibir".
        sem_acao(b, "arquivar")
        sem_acao(b, "desarquivar")
        expect(pag.locator("#mostrar")).to_have_count(0)
        expect(pag.locator('#barra-sel [data-lote="arquivar"]')).to_have_count(0)
        botao(a, "analisar").click()
        expect(a.locator(".selo-st")).to_have_text("Na fila")
        expect(a.locator('.acao-principal[data-acao="cancelar"]')).to_be_visible()
        assert pipeline.FILA_ANALISE.get_nowait()["modo"] == "analisar"

        adm = pagina(browser, admin, erros)
        tomar = botao(linha(adm, terceiro), "assumir")
        tomar.click()
        adm.get_by_role("dialog").get_by_role("button", name="Voltar").click()
        tomar = botao(linha(adm, terceiro), "assumir")
        tomar.click()
        adm.get_by_role("dialog").get_by_role("button", name="Assumir processo").click()
        expect(botao(linha(adm, terceiro), "liberar")).to_be_visible()
        pag.reload()
        expect(c.locator(".resp-col")).to_contain_text("Admin")
        expect(c.locator("[data-mais], [data-acao]")).to_have_count(0)

        # O sistema é escolhido no painel: o item Intimações não abre página, só expande a lista dos
        # tribunais — que, na página de intimações, já vem aberta, com o TJPR e os seus dois sistemas.
        expect(pag.locator('[data-p=intimacoes]')).to_have_attribute("aria-expanded", "true")
        pag.locator('#submenu-intimacoes [data-sub=eproc]').click()    # TJPR › Eproc (subitem)
        pag.locator("#situacao-lista").get_by_label("Com prazo em aberto").check()
        ep = linha(pag, eid)
        expect(botao(ep, "reservar")).to_be_visible()
        pag.keyboard.press("Escape")
        conferir_coluna(pag)
        sem_acao(ep, "protocolar")
        sem_acao(ep, "renunciar")
        for largura in [390, 320]:
            pag.set_viewport_size({"width": largura, "height": 844})
            assert ep.locator("td:last-child").evaluate("""celula => {
              const grupo = celula.getBoundingClientRect();
              return grupo.y >= celula.previousElementSibling.getBoundingClientRect().bottom &&
                [...celula.querySelectorAll('.acoes-linha > button')].every(b => {
                  const r = b.getBoundingClientRect();
                  return r.width >= 40 && r.height >= 44 && r.left >= 0 && r.right <= document.documentElement.clientWidth;
                });
            }""")
        ep.locator('.acao-principal[data-acao="gerar"]').click()
        expect(ep.locator('.acao-principal[data-acao="cancelar"]')).to_be_visible()
        assert pipeline.FILA_COLETA["eproc"].get_nowait()["id"] == eid
        assert not erros, erros
        browser.close()
    print("Ações por processo, página do processo, seleção em lote, responsáveis, concorrência, teclado e celular verificados.")


if __name__ == "__main__":
    main_teste()
