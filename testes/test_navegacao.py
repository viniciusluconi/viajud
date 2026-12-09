"""Painel de navegação em árvore e barra de endereço (padrão do Windows 11), página do processo, seleção entre páginas e
filtros da mesa em banco temporário."""
import re

from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

from test_acoes_fila import pagina
from test_protocolo_projudi import db, main, pipeline


def conferir_acesso(browser, cliente, erros):
    pag = pagina(browser, cliente, erros, aguardar_fila=False)
    expect(pag.get_by_role("button", name="Menu de acesso")).to_have_count(0)      # o menu só repetia a própria tela
    # Um portal por sistema: Projudi e o eproc de cada tribunal (TJPR, TJSC, TJRS, JFPR, JFSC, JFRS).
    expect(pag.locator("#portais-entrada a")).to_have_count(7)
    pag.get_by_label("Nome", exact=True).fill("Equipe")
    pag.get_by_label("Usuário", exact=True).fill("equipe")
    pag.get_by_label("Senha", exact=True).fill("testes")
    pag.get_by_role("button", name="Mostrar senha").click()
    expect(pag.locator("#senha-entrada")).to_have_attribute("type", "text")
    pag.get_by_role("button", name="Ocultar senha").click()
    pag.get_by_role("button", name="Criar e entrar").click()
    perfil = pag.get_by_role("button", name="Perfil de Equipe")
    perfil.click()
    pag.get_by_role("button", name="Sair", exact=True).click()
    expect(pag.get_by_role("heading", name="Entrar no sistema")).to_be_visible()
    pag.get_by_label("Usuário", exact=True).fill("equipe")
    pag.get_by_label("Senha", exact=True).fill("incorreta")
    pag.get_by_role("button", name="Entrar", exact=True).click()
    expect(pag.locator("#erro-entrada")).to_be_visible()
    pag.get_by_label("Senha", exact=True).fill("testes")
    pag.get_by_role("button", name="Entrar", exact=True).click()
    expect(perfil).to_be_visible()
    return pag


def abrir_tribunais(pag):
    """A lista dos tribunais abre junto com a página de intimações; garante que está aberta."""
    item = pag.locator('.painel-nav [data-p="intimacoes"]')
    if item.get_attribute("aria-expanded") != "true":
        item.click()


def conferir_cabecalho(pag):
    perfil = pag.get_by_role("button", name="Perfil de Equipe")
    perfil.focus()
    pag.keyboard.press("ArrowDown")
    expect(pag.get_by_role("link", name="Meu perfil")).to_be_focused()
    pag.keyboard.press("End")
    expect(pag.get_by_role("button", name="Sair", exact=True)).to_be_focused()
    pag.keyboard.press("Escape")
    expect(perfil).to_be_focused()
    expect(perfil).to_have_attribute("aria-expanded", "false")
    # As seções de Intimações e Configurações ficam no painel de navegação (sem abas na página). Os subitens
    # abrem em árvore dentro do próprio painel, recuados sob o item; nada fica aberto sozinho.
    sub_intimacoes = pag.locator("#submenu-intimacoes")
    item_intimacoes = pag.locator('.painel-nav [data-p="intimacoes"]')
    expect(item_intimacoes).not_to_have_attribute("href", re.compile(".*"))
    # Na página de intimações a lista do módulo já vem aberta, com os tribunais.
    expect(item_intimacoes).to_have_attribute("aria-expanded", "true")
    expect(sub_intimacoes).to_be_visible()
    endereco = pag.url
    painel = pag.locator(".painel-nav").bounding_box()
    caixa_sub = sub_intimacoes.bounding_box()
    caixa_item = item_intimacoes.bounding_box()
    # A lista fica dentro do painel e abaixo do item; o rótulo do subitem começa onde começa o do item.
    assert caixa_sub["x"] + caixa_sub["width"] <= painel["x"] + painel["width"]
    assert caixa_sub["y"] >= caixa_item["y"] + caixa_item["height"]
    rotulo_item = item_intimacoes.locator(".rotulo-nav").bounding_box()
    rotulo_sub = sub_intimacoes.locator(".item-nav .rotulo-nav").first.bounding_box()
    assert abs(rotulo_sub["x"] - rotulo_item["x"]) <= 1
    # Sem "Todas": o próprio item Intimações não abre página (só abre a lista); um item por tribunal, e o TJPR,
    # com dois sistemas, abre os seus Projudi e Eproc, já expandidos com a lista.
    expect(sub_intimacoes.locator('[data-sub="todas"]')).to_have_count(0)
    expect(sub_intimacoes.locator("[data-sub], [data-grupo]").first).to_have_attribute("data-grupo", "tjpr")
    tjpr = sub_intimacoes.locator("[data-grupo=tjpr]")
    expect(tjpr).to_have_attribute("aria-expanded", "true")
    projudi = sub_intimacoes.get_by_role("link", name="Projudi")
    expect(projudi).to_be_visible()
    # O sistema fica um degrau adiante do tribunal (as linhas ocupam a largura toda; o recuo é do rótulo).
    assert projudi.locator(".rotulo-nav").bounding_box()["x"] > tjpr.locator(".rotulo-nav").bounding_box()["x"]
    expect(projudi).to_have_attribute("aria-current", "page")
    expect(sub_intimacoes.get_by_role("link", name="Eproc")).not_to_have_attribute("aria-current", "page")
    for tribunal in ("TJSC", "TJRS", "JFPR", "JFSC", "JFRS"):      # um sistema só: o próprio tribunal é o item
        expect(sub_intimacoes.locator(f'[data-sub="eproc_{tribunal.lower()}"]')).to_contain_text(tribunal)
    tjpr.click()                                                   # o item do tribunal recolhe os seus sistemas
    expect(tjpr).to_have_attribute("aria-expanded", "false")
    expect(projudi).to_be_hidden()
    tjpr.click()
    expect(projudi).to_be_visible()
    item_intimacoes.click()                                        # e o item do módulo recolhe a lista inteira
    expect(item_intimacoes).to_have_attribute("aria-expanded", "false")
    expect(sub_intimacoes).to_be_hidden()
    assert pag.url == endereco                                     # abrir e recolher não troca de página
    item_intimacoes.click()
    expect(sub_intimacoes).to_be_visible()
    expect(pag.get_by_role("tab")).to_have_count(0)
    expect(pag.locator("#secao-mesa")).to_have_text("TJPR (Projudi)")
    # O caminho da página fica no título (o cabeçalho não tem mais barra de endereço).
    expect(pag.locator(".cabecalho-app .endereco, #trilha-endereco")).to_have_count(0)
    caminho = pag.locator(".titulo-pagina h1 > .migalha")
    expect(caminho).to_have_text("Intimações")
    expect(caminho).not_to_have_attribute("href", re.compile(".*"))     # Intimações não tem página própria
    # No cabeçalho, só o botão do painel e o menu do usuário.
    expect(pag.locator(".botoes-navegacao button")).to_have_count(1)
    expect(pag.locator('.cabecalho-app [data-nav]:not([data-nav=painel])')).to_have_count(0)
    # Configurações não tem lista no menu: as seções ficam na barra lateral secundária da própria página.
    expect(pag.locator('.painel-nav [data-p="configuracoes"][aria-expanded]')).to_have_count(0)
    expect(pag.locator("#submenu-configuracoes")).to_have_count(0)
    # Sem atalhos repetidos: a busca fica só na mesa.
    expect(pag.get_by_role("button", name="Busca rápida de processo")).to_have_count(0)
    expect(pag.get_by_role("button", name="Seções de configurações")).to_have_count(0)
    expect(pag.locator("#alternar-filtros")).to_have_count(0)
    expect(pag.get_by_label("Ordenar por")).to_be_visible()
    expect(pag.locator(".nav [data-p][aria-current] .rotulo-nav")).to_have_text("Intimações")
    # Situações sem processos ficam ocultas; "Limpar filtros" só aparece com filtro aplicado.
    expect(pag.locator('#chips [data-f="erro"]')).to_be_hidden()
    expect(pag.locator('#chips [data-f="novas"]')).to_be_visible()
    expect(pag.get_by_role("button", name="Limpar filtros")).to_be_hidden()
    pag.locator('#chips [data-f="novas"]').click()
    expect(pag.get_by_role("button", name="Limpar filtros")).to_be_visible()
    pag.get_by_role("button", name="Limpar filtros").click()
    expect(pag.locator('#chips [data-f="todas"]')).to_have_attribute("aria-pressed", "true")


def conferir_tamanho_chat(pag):
    """Tamanho das respostas do chat: a lista do app (não a do navegador), aberta para cima do botão."""
    pag.evaluate("location.hash = '#chat/nova'")
    botao = pag.locator("#chat-tamanho")
    expect(botao).to_have_text("Concisa")
    expect(pag.locator("#chat-tamanho select, select#chat-tamanho")).to_have_count(0)
    botao.click()
    lista = pag.get_by_role("menu", name="Tamanho das respostas da IA")
    expect(lista).to_be_visible()
    expect(botao).to_have_attribute("aria-expanded", "true")
    opcoes = lista.get_by_role("menuitemradio")
    expect(opcoes).to_have_text(["Concisa", "Equilibrada", "Detalhada"])
    expect(opcoes.first).to_have_attribute("aria-checked", "true")
    expect(opcoes.first).to_be_focused()
    assert lista.bounding_box()["y"] + lista.bounding_box()["height"] <= botao.bounding_box()["y"], "a lista abre para cima"
    botao.click()                                                  # o botão também fecha a lista
    expect(lista).to_have_count(0)
    expect(botao).to_have_attribute("aria-expanded", "false")
    botao.focus()
    pag.keyboard.press("ArrowUp")                                  # pelo teclado: abre, desce e escolhe
    pag.keyboard.press("ArrowDown")
    pag.keyboard.press("Enter")
    expect(botao).to_have_text("Equilibrada")
    expect(botao).to_have_attribute("aria-label", "Tamanho das respostas da IA: Equilibrada")
    pag.wait_for_function("S.eu.chat_respostas === 'equilibrada'")
    botao.click()
    expect(pag.get_by_role("menuitemradio", name="Equilibrada")).to_have_attribute("aria-checked", "true")
    pag.keyboard.press("Escape")
    expect(botao).to_be_focused()
    pag.evaluate("location.hash = '#intimacoes/projudi'")
    expect(pag.locator("#tbody tr").first).to_be_visible()


def conferir_carregamento(pag):
    pendentes = []
    pag.route("**/sonda-*", lambda rota: pendentes.append(rota))
    pag.evaluate("void Promise.allSettled([GET('/sonda-1'), GET('/sonda-2')])")
    barra = pag.get_by_role("progressbar", name="Carregando dados")
    expect(barra).to_be_visible()
    assert len(pendentes) == 2
    pendentes.pop().fulfill(json={})
    expect(barra).to_be_visible()
    pendentes.pop().fulfill(status=503, json={"detail": "Indisponível"})
    expect(barra).to_be_hidden()
    pag.evaluate("void GET('/sonda-silenciosa', true)")
    pag.wait_for_timeout(200)
    expect(barra).to_be_hidden()
    pendentes.pop().fulfill(json={})
    pag.unroute("**/sonda-*")


def main_teste():
    db.iniciar()
    cliente = TestClient(main.app)
    casos = [{"numero": f"{n:07d}-12.2026.8.16.0001", "intimacoes": [{"evento": "Decisão" if n == 27 else "Despacho"}]}
             for n in range(1, 28)]
    pipeline.gravar_lista("projudi", casos, [], "ok")
    pipeline.gravar_lista("eproc", casos[:1], [], "ok")

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        erros = []
        pag = conferir_acesso(browser, cliente, erros)
        conferir_cabecalho(pag)
        conferir_tamanho_chat(pag)
        conferir_carregamento(pag)
        linhas = pag.locator("#tbody tr[data-id]")
        expect(linhas).to_have_count(27)
        pag.get_by_label("Por página").select_option("25")
        expect(linhas).to_have_count(25)
        pag.get_by_role("button", name="Próxima página").click()
        expect(pag.locator("#qtd-fila")).to_have_text("26 a 27 de 27 intimações")
        pag.locator("#sel-todos").check()
        pag.get_by_role("button", name="Página anterior").click()
        expect(pag.locator("tbody input:checked")).to_have_count(0)
        expect(pag.locator("#barra-sel strong")).to_contain_text("2")
        pag.get_by_role("button", name="Limpar seleção").click()

        pag.get_by_label("Pesquisar processo").fill("decisao")
        expect(linhas).to_have_count(1)
        expect(linhas).to_contain_text("Decisão")
        pag.get_by_label("Pesquisar processo").fill(casos[-1]["numero"])
        expect(linhas).to_have_count(1)
        mais = linhas.get_by_role("button", name="Mais ações", exact=False)
        altura = linhas.bounding_box()["height"]
        mais.focus()
        pag.keyboard.press("Enter")
        expect(mais).to_have_attribute("aria-expanded", "true")
        menu = linhas.get_by_role("menu")
        expect(menu.get_by_role("menuitem").first).to_be_focused()
        assert linhas.bounding_box()["height"] == altura
        pag.keyboard.press("End")
        expect(menu.get_by_role("menuitem").last).to_be_focused()
        pag.keyboard.press("Escape")
        expect(mais).to_be_focused()
        expect(menu).to_be_hidden()

        # A linha abre a página do processo; a volta preserva a pesquisa e devolve o foco à linha.
        linhas.locator(".ev-col").click()
        expect(pag.locator("#titulo-processo")).to_have_text(casos[-1]["numero"])
        assert pag.evaluate("location.hash").startswith("#processo/")
        expect(pag.locator(".nav [data-p][aria-current] .rotulo-nav")).to_have_text("Intimações")
        expect(pag.get_by_role("tab", name="Intimações")).to_have_attribute("aria-selected", "true")
        expect(pag.get_by_role("tab", name="Análise")).to_have_count(0)
        expect(pag.get_by_role("tab", name="Autos")).to_have_count(0)
        pag.get_by_role("tab", name="Peça").click()
        expect(pag.locator('[data-rascunho="orientacao"]')).to_be_visible()
        # O bloco fixo (cabeçalho e abas) não se desloca ao rolar: só o resto da página corre por baixo.
        if pag.viewport_size["width"] > 760:
            pag.evaluate("""() => { const d = document.createElement('div'); d.id = 'espaco-teste'; d.style.height = '3000px';
                document.querySelector('.proc-painel:not([hidden])').append(d); }""")
            topo = pag.locator(".proc-fixo").bounding_box()["y"]
            pag.evaluate("document.querySelector('#area-rolagem').scrollTop = 400")
            pag.wait_for_function("document.querySelector('#area-rolagem').scrollTop >= 400")
            assert pag.locator(".proc-fixo").bounding_box()["y"] == topo, "o bloco fixo se deslocou ao rolar"
            pag.evaluate("document.querySelector('#espaco-teste').remove(); document.querySelector('#area-rolagem').scrollTop = 0")
        pag.go_back()
        expect(linhas).to_have_count(1)
        expect(linhas.locator("a.numero-processo")).to_be_focused()
        expect(pag.get_by_label("Pesquisar processo")).to_have_value(casos[-1]["numero"])
        linhas.locator("a.numero-processo").click()
        expect(pag.get_by_role("link", name="Voltar às intimações")).to_have_count(0)
        abrir_tribunais(pag)
        pag.locator('.painel-nav [data-sub="projudi"]').click()     # pelo painel, o foco também volta à linha
        expect(linhas.locator("a.numero-processo")).to_be_focused()
        pag.get_by_role("button", name="Limpar filtros").click()

        # A troca de sistema pelo painel de navegação mantém a pesquisa e não redesenha a página.
        pag.get_by_label("Pesquisar processo").fill("despacho")
        abrir_tribunais(pag)
        pag.locator("#submenu-intimacoes").get_by_role("link", name="Eproc").click()
        expect(pag.get_by_role("region", name="Intimações · TJPR (Eproc)")).to_be_visible()
        expect(pag.locator("#secao-mesa")).to_have_text("TJPR (Eproc)")
        expect(pag.locator("#submenu-intimacoes").get_by_role("link", name="Eproc")).to_have_attribute("aria-current", "page")
        assert pag.evaluate("location.hash") == "#intimacoes/eproc"
        pag.locator("#situacao-lista").get_by_label("Com prazo em aberto").check()
        expect(linhas).to_have_count(1)
        expect(pag.get_by_label("Pesquisar processo")).to_have_value("despacho")
        pag.get_by_role("button", name="Limpar filtros").click()
        # Configurações › Tribunais › o bloco do tribunal aberto na mesa.
        pag.get_by_role("link", name="Configurações", exact=True).click()
        pag.get_by_role("link", name=re.compile(r"^Configurar o TJPR \(Eproc\)")).click()
        expect(pag.get_by_role("region", name="eproc")).to_be_visible()
        expect(pag.get_by_role("region", name="Projudi")).to_be_hidden()
        expect(pag.locator("#secao-config")).to_have_text("Tribunais › TJPR (Eproc)")
        expect(pag.locator("#secao-config a.migalha")).to_have_text("Tribunais")
        expect(pag.locator("#secao-config a.migalha")).to_have_attribute("href", "#configuracoes/tribunais")
        expect(pag.locator(".titulo-pagina h1 > a.migalha")).to_have_attribute("href", "#configuracoes")
        expect(pag.get_by_role("link", name="Voltar aos tribunais")).to_be_visible()
        pag.get_by_role("region", name="eproc").get_by_text("Endereço de login diferente do padrão").click()
        campo = pag.locator('[data-cfg="eproc_url_login"]')
        campo.fill("https://exemplo.test/")
        expect(pag.locator(".nav-secundaria [aria-current]")).to_have_text("Tribunais")      # o tribunal fica em Tribunais
        equipe = pag.locator(".nav-secundaria").get_by_role("link", name="Equipe", exact=True)
        expect(pag.locator(".nav-secundaria").get_by_text("senha")).to_have_count(0)        # a senha fica em Meu perfil
        equipe.click()
        expect(pag.get_by_role("region", name="Equipe")).to_be_visible()
        expect(pag.get_by_role("region", name="eproc")).to_be_hidden()
        expect(pag.locator("#secao-config")).to_have_text("Equipe")
        expect(pag.locator("#secao-config a.migalha")).to_have_count(0)
        expect(equipe).to_have_attribute("aria-current", "page")
        assert pag.evaluate("location.hash") == "#configuracoes/equipe"
        pag.go_back()
        expect(pag.get_by_role("region", name="eproc")).to_be_visible()
        expect(campo).to_have_value("https://exemplo.test/")

        pag.set_viewport_size({"width": 320, "height": 750})
        perfil = pag.get_by_role("button", name="Perfil de Equipe")
        perfil.click()
        expect(pag.get_by_role("button", name="Sair", exact=True)).to_be_visible()
        # Tela estreita: o painel de navegação fica escondido e abre por cima do conteúdo pelo botão de menu.
        painel = pag.get_by_role("button", name="Mostrar ou ocultar o painel de navegação")
        expect(pag.locator(".painel-nav")).to_be_hidden()
        painel.click()
        expect(perfil).to_have_attribute("aria-expanded", "false")
        expect(pag.locator(".painel-nav")).to_be_visible()
        for item in pag.locator(".painel-nav a.item-nav").all():          # o painel cabe na tela
            caixa = item.bounding_box()
            if caixa:
                assert 0 <= caixa["x"] and caixa["x"] + caixa["width"] <= 320
        # Em Configurações, a lista de Intimações fica recolhida; ao abri-la, os tribunais vêm junto, em árvore
        # dentro do drawer (o mesmo comportamento das telas largas).
        grupo_nav = lambda chave: pag.locator(f'.painel-nav [data-grupo-nav="{chave}"]')
        expect(grupo_nav("intimacoes")).to_have_attribute("data-aberto", "false")
        pag.locator('.painel-nav [data-p="intimacoes"]').click()
        expect(grupo_nav("intimacoes")).to_have_attribute("data-aberto", "true")
        expect(grupo_nav("intimacoes/tjpr")).to_have_attribute("data-aberto", "true")
        pag.locator("#submenu-intimacoes").get_by_role("link", name="Eproc").click()
        expect(pag.locator(".painel-nav")).to_be_hidden()               # escolhido o item, o painel fecha
        expect(pag.get_by_label("Pesquisar processo")).to_be_visible()
        expect(pag.get_by_label("Ordenar por")).to_be_visible()
        mais = linhas.first.locator("[data-mais]")
        mais.click()
        menu = linhas.first.get_by_role("menu")
        caixa = menu.bounding_box()
        assert 0 <= caixa["x"] and caixa["x"] + caixa["width"] <= 320
        assert 0 <= caixa["y"] and caixa["y"] + caixa["height"] <= 750
        pag.get_by_label("Pesquisar processo").click()
        expect(menu).to_be_hidden()
        pag.locator("input[data-sel]").first.check()
        pag.get_by_role("button", name="Ações em lote").click()
        pag.get_by_role("button", name="Limpar seleção").click()
        expect(pag.locator("#barra-sel")).to_be_hidden()
        linhas.first.locator("a.numero-processo").click()
        expect(pag.locator("#titulo-processo")).to_be_visible()
        sem_rolagem_lateral = "(a => a.scrollWidth <= a.clientWidth)(document.getElementById('area-rolagem'))"
        assert pag.evaluate(sem_rolagem_lateral)
        painel.click()
        pag.get_by_role("link", name="Aprendizado", exact=True).click()
        expect(pag.get_by_label("Texto da nova regra")).to_be_visible()
        expect(pag.get_by_role("button", name="Gerar nova regra")).to_be_visible()
        expect(pag.get_by_label("Escopo de aplicação")).to_have_count(0)   # o escopo é escolhido pela IA
        painel.click()
        pag.get_by_role("link", name="Cálculos", exact=True).click()
        pag.locator('[data-calc=add-parcela]').click()
        expect(pag.get_by_label("Descrição da parcela 2")).to_be_focused()
        pag.get_by_label("Remover parcela 2").click()
        expect(pag.locator('[data-calc=add-parcela]')).to_be_focused()
        assert pag.evaluate(sem_rolagem_lateral)
        assert not erros, erros
        browser.close()
    print("Acesso, perfil, filtros, carregamento, painel de navegação, barra de endereço, página do processo, seleção entre páginas e navegação a 320 px verificados.")


if __name__ == "__main__":
    main_teste()
