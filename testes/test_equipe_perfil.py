"""Equipe e Meu perfil: cadastro, edição, desativação e exclusão de usuários; dados, senha e sessões do próprio usuário;
migração do banco anterior à 2.10; telas no computador e no celular, em banco temporário.

PLAYWRIGHT_BROWSERS_PATH=/opt/viajud/ms-playwright ../venv/bin/python testes/test_equipe_perfil.py
"""
import os
import sqlite3
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
DADOS = TemporaryDirectory()
os.environ["VIAJUD_DADOS"] = DADOS.name

from fastapi.testclient import TestClient  # noqa: E402
from playwright.sync_api import expect, sync_playwright  # noqa: E402

from app import auth, db, main, pipeline  # noqa: E402
from app.config import BANCO  # noqa: E402

H = {"X-VIAJUD": "1"}


def migrar_banco_antigo():
    """Banco no formato anterior (sem as colunas ativo e ultimo_acesso), com o administrador já cadastrado."""
    with sqlite3.connect(BANCO) as con:
        con.execute("CREATE TABLE usuarios (id INTEGER PRIMARY KEY, nome TEXT NOT NULL, login TEXT NOT NULL UNIQUE COLLATE NOCASE, "
                    "senha_hash TEXT NOT NULL, admin INTEGER NOT NULL DEFAULT 0, criado_em TEXT)")
        con.execute("INSERT INTO usuarios(nome, login, senha_hash, admin, criado_em) VALUES(?,?,?,?,?)",
                    ("Admin Antigo", "adm", auth.hash_senha("testes"), 1, "2026-11-20 10:00:00"))
    db.iniciar()
    colunas = {r["name"] for r in db.todos("PRAGMA table_info(usuarios)")}
    assert {"ativo", "ultimo_acesso"} <= colunas, colunas
    assert db.um("SELECT ativo, ultimo_acesso FROM usuarios WHERE login='adm'") == {"ativo": 1, "ultimo_acesso": None}
    db.iniciar()                                       # a partida seguinte não repete a migração


def entrar(login, senha="testes"):
    cliente = TestClient(main.app)
    r = cliente.post("/api/login", json={"login": login, "senha": senha}, headers=H)
    assert r.is_success, r.text
    return cliente


def recusado(login, senha):
    return TestClient(main.app).post("/api/login", json={"login": login, "senha": senha}, headers=H)


def testar_equipe_api():
    adm = entrar("adm")
    assert db.um("SELECT ultimo_acesso FROM usuarios WHERE login='adm'")["ultimo_acesso"]     # o login conta como acesso
    criar = lambda dados: adm.post("/api/usuarios", json=dados, headers=H)
    assert criar({"nome": "Bruno", "login": "bruno", "senha": "testes"}).is_success
    assert criar({"nome": "Outro", "login": "BRUNO", "senha": "testes"}).status_code == 400          # login repetido
    assert criar({"nome": "Outro", "login": "dois nomes", "senha": "testes"}).status_code == 400     # com espaço
    assert criar({"nome": "   ", "login": "vazio", "senha": "testes"}).status_code == 400
    assert criar({"nome": "Curta", "login": "curta", "senha": "123"}).status_code == 400
    bruno = entrar("bruno")
    assert bruno.get("/api/usuarios").status_code == 403                     # só o administrador vê a equipe
    assert bruno.patch("/api/usuarios/1", json={"nome": "X"}, headers=H).status_code == 403
    lista = {u["login"]: u for u in adm.get("/api/usuarios").json()}
    assert lista["adm"]["eu"] and not lista["adm"]["pode_excluir"] and lista["bruno"]["pode_excluir"]
    assert lista["bruno"]["ativo"] is True and lista["bruno"]["admin"] is False and lista["bruno"]["ultimo_acesso"]
    assert "senha_hash" not in lista["bruno"] and "historico" not in lista["adm"]
    uid = lista["bruno"]["id"]
    alterar = lambda dados, quem=uid: adm.patch(f"/api/usuarios/{quem}", json=dados, headers=H)

    # Edição: nome e usuário mudam sem derrubar a sessão; usuário repetido e nome vazio são recusados.
    assert alterar({"nome": "  Bruno   Lima ", "login": "blima", "admin": False}).is_success
    assert bruno.get("/api/perfil").json()["login"] == "blima"
    assert bruno.get("/api/estado-inicial").json()["usuario"]["nome"] == "Bruno Lima"
    assert alterar({"login": "ADM"}).status_code == 400
    assert alterar({"nome": ""}).status_code == 400

    # Nova senha definida pelo administrador: a pessoa sai de todos os aparelhos e entra com a senha nova.
    assert alterar({"senha": "123"}).status_code == 400
    assert alterar({"senha": "nova-senha"}).is_success
    assert bruno.get("/api/perfil").status_code == 401
    assert recusado("blima", "testes").status_code == 401
    bruno = entrar("blima", "nova-senha")

    # Desativação: sai na hora, não entra mais e devolve os processos reservados; a reativação devolve o acesso.
    pipeline.gravar_lista("projudi", [{"numero": "0000001-11.2026.8.16.0001", "intimacoes": [{"evento": "Despacho"}]}], [], "ok")
    pid = pipeline.listar_fila("projudi")[0]["id"]
    assert bruno.post(f"/api/processos/{pid}/assumir", json={"responsavel_esperado": None}, headers=H).is_success
    assert pipeline.carregar(pid)["bloqueado_por"] == uid
    assert alterar({"ativo": False}).is_success
    assert bruno.get("/api/fila?sistema=projudi").status_code == 401
    r = recusado("blima", "nova-senha")
    assert r.status_code == 403 and "desativado" in r.json()["detail"]
    assert pipeline.carregar(pid)["bloqueado_por"] is None
    assert not next(u for u in adm.get("/api/usuarios").json() if u["id"] == uid)["ativo"]
    assert alterar({"ativo": True}).is_success
    bruno = entrar("blima", "nova-senha")

    # O administrador não tira o próprio acesso.
    assert alterar({"ativo": False}, 1).status_code == 400
    assert alterar({"admin": False}, 1).status_code == 400
    assert adm.delete("/api/usuarios/1", headers=H).status_code == 400

    # Exclusão só de quem não tem histórico: com peça registrada, o caminho é desativar.
    db.executar("INSERT INTO versoes(processo_id, versao, usuario_id, criado_em) VALUES(?,?,?,?)", (pid, 1, uid, db.agora()))
    assert not next(u for u in adm.get("/api/usuarios").json() if u["id"] == uid)["pode_excluir"]
    r = adm.delete(f"/api/usuarios/{uid}", headers=H)
    assert r.status_code == 400 and "Desative" in r.json()["detail"]
    assert criar({"nome": "Carla", "login": "carla", "senha": "testes"}).is_success
    carla = next(u for u in adm.get("/api/usuarios").json() if u["login"] == "carla")
    assert adm.delete(f"/api/usuarios/{carla['id']}", headers=H).is_success
    assert adm.delete(f"/api/usuarios/{carla['id']}", headers=H).status_code == 404
    assert "carla" not in {u["login"] for u in adm.get("/api/usuarios").json()}
    return adm, bruno


def testar_perfil_api(bruno):
    p = bruno.get("/api/perfil").json()
    assert p["nome"] == "Bruno Lima" and p["login"] == "blima" and p["admin"] is False and p["sessoes"] == 1
    assert "senha_hash" not in p
    mudar = lambda dados: bruno.patch("/api/perfil", json=dados, headers=H)
    assert mudar({"nome": " "}).status_code == 400
    assert mudar({"login": "adm"}).status_code == 400
    assert mudar({"login": "com espaço"}).status_code == 400
    r = mudar({"nome": "Bruno   Lima Souza", "login": "bruno"})
    assert r.is_success and r.json()["nome"] == "Bruno Lima Souza" and r.json()["login"] == "bruno"
    assert mudar({"login": "BRUNO"}).is_success                     # só a caixa muda: continua o mesmo usuário
    assert mudar({"login": "bruno"}).is_success
    # Troca de senha: confere a atual, exige o mínimo e encerra as outras sessões (a deste aparelho continua).
    outro, terceiro = entrar("bruno", "nova-senha"), entrar("bruno", "nova-senha")
    assert bruno.get("/api/perfil").json()["sessoes"] == 3
    senha = lambda atual, nova: bruno.post("/api/senha", json={"atual": atual, "nova": nova}, headers=H)
    assert senha("errada", "outra-senha").status_code == 400
    assert senha("nova-senha", "123").status_code == 400
    r = senha("nova-senha", "outra-senha")
    assert r.is_success and r.json()["sessoes_encerradas"] == 2
    assert outro.get("/api/perfil").status_code == 401 and terceiro.get("/api/perfil").status_code == 401
    assert bruno.get("/api/perfil").json()["sessoes"] == 1
    # "Sair dos outros aparelhos" encerra as demais sessões.
    quarto = entrar("bruno", "outra-senha")
    assert bruno.post("/api/perfil/sessoes/encerrar", headers=H).json() == {"encerradas": 1}
    assert quarto.get("/api/perfil").status_code == 401 and bruno.get("/api/perfil").is_success


def pagina(browser, cliente, erros, largura=1280, altura=800, toque=False):
    pag = browser.new_context(viewport={"width": largura, "height": altura}, has_touch=toque).new_page()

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
    expect(pag.locator("#tbody tr").first).to_be_visible()
    return pag


def conferir_toque(browser, cliente, erros):
    """Em tela de toque (pointer: coarse), a barra lateral volta aos alvos de 44 px."""
    pag = pagina(browser, cliente, erros, toque=True)
    assert pag.evaluate("matchMedia('(pointer: coarse)').matches"), "o navegador de teste não emulou o toque"
    itens = pag.locator(".painel-nav .item-nav:visible")
    assert itens.count() and all(item.bounding_box()["height"] >= 44 for item in itens.all())
    pag.context.close()


def conferir_equipe(pag):
    # A mesa mantém linhas compactas. A barra lateral segue a Sidebar do shadcn/ui: com mouse, itens de 32 px e subitens de
    # 28 px (acima dos 24 px da WCAG 2.5.8); em telas de toque, 44 px (pointer: coarse, conferido em conferir_toque).
    assert pag.locator("#tbody tr[data-id]").first.bounding_box()["height"] <= 44
    pag.get_by_role("link", name="Configurações", exact=True).click()
    itens = pag.locator(".nav-secundaria a")
    # Os tribunais (Projudi e o eproc de cada um) ficam juntos em Tribunais, com um bloco por sistema.
    expect(itens).to_have_text(["Tribunais", "Inteligência artificial", "Geração e cálculo", "Equipe"])
    assert all(item.bounding_box()["height"] >= 28 for item in itens.all())
    itens.last.click()
    regiao = pag.get_by_role("region", name="Equipe")
    linhas = regiao.locator("tbody tr")
    expect(linhas).to_have_count(2)
    assert pag.evaluate("location.hash") == "#configuracoes/equipe"
    assert all(linha.bounding_box()["height"] <= 40 for linha in linhas.all())
    eu = regiao.locator("tr", has_text="Admin Antigo")
    expect(eu.get_by_text("Você", exact=True)).to_be_visible()
    expect(eu.get_by_role("link", name="Meu perfil")).to_have_attribute("href", "#perfil")
    expect(eu.locator("[data-mais], [data-equipe]")).to_have_count(0)       # os próprios dados ficam em Meu perfil

    # Novo usuário: o erro aparece na janela, sem perder o que foi digitado.
    regiao.get_by_role("button", name="Novo usuário").click()
    janela = pag.get_by_role("dialog", name="Novo usuário")
    janela.get_by_label("Nome", exact=True).fill("Daniel Rocha")
    janela.get_by_label("Usuário", exact=True).fill("bruno")
    janela.get_by_label("Senha", exact=True).fill("segredo1")
    janela.get_by_label("Função", exact=True).select_option("admin")
    janela.get_by_role("button", name="Cadastrar").click()
    expect(janela.get_by_role("alert")).to_have_text("Já existe um usuário com esse login.")
    expect(janela.get_by_label("Nome", exact=True)).to_have_value("Daniel Rocha")
    janela.get_by_label("Usuário", exact=True).fill("daniel")
    janela.get_by_role("button", name="Cadastrar").click()
    expect(janela).to_have_count(0)
    daniel = regiao.locator("tr", has_text="Daniel Rocha")
    expect(daniel).to_contain_text("Administrador")
    expect(daniel.get_by_role("button", name="Editar · Daniel Rocha")).to_be_focused()
    assert db.um("SELECT admin FROM usuarios WHERE login='daniel'")["admin"] == 1

    # Edição pela mesma janela, sem a senha.
    daniel.get_by_role("button", name="Editar · Daniel Rocha").click()
    janela = pag.get_by_role("dialog", name="Editar usuário")
    expect(janela.get_by_label("Senha", exact=True)).to_have_count(0)
    janela.get_by_label("Nome", exact=True).fill("Daniel Rocha Lima")
    janela.get_by_label("Função", exact=True).select_option("equipe")
    janela.get_by_role("button", name="Salvar").click()
    daniel = regiao.locator("tr", has_text="Daniel Rocha Lima")
    expect(daniel).to_contain_text("Usuário da equipe")

    # Mais ações: redefinir senha, desativar, reativar e excluir (só quem não tem histórico).
    mais = daniel.get_by_role("button", name="Mais ações de Daniel Rocha Lima")
    menu = daniel.get_by_role("menu")
    mais.click()
    expect(menu.get_by_role("menuitem")).to_have_text(["Redefinir senha", "Desativar acesso", "Excluir"])
    menu.get_by_role("menuitem", name="Redefinir senha · Daniel Rocha Lima").click()
    janela = pag.get_by_role("dialog", name="Redefinir senha")
    senha = janela.get_by_label("Nova senha", exact=True)
    senha.fill("senha-do-daniel")
    janela.get_by_role("button", name="Mostrar nova senha").click()
    expect(senha).to_have_attribute("type", "text")
    janela.get_by_role("button", name="Redefinir senha").click()
    expect(janela).to_have_count(0)
    expect(mais).to_be_focused()
    assert recusado("daniel", "senha-do-daniel").is_success
    mais.click()
    menu.get_by_role("menuitem", name="Desativar acesso · Daniel Rocha Lima").click()
    pag.get_by_role("dialog", name="Desativar acesso").get_by_role("button", name="Desativar acesso").click()
    expect(daniel.locator(".selo-st")).to_have_text("Desativado")
    expect(regiao.get_by_role("status")).to_have_text("2 usuários ativos · 1 desativado")
    expect(mais).to_be_focused()
    assert recusado("daniel", "senha-do-daniel").status_code == 403
    mais.click()
    menu.get_by_role("menuitem", name="Reativar acesso · Daniel Rocha Lima").click()
    expect(daniel.locator(".selo-st")).to_have_text("Ativo")
    mais.click()
    menu.get_by_role("menuitem", name="Excluir · Daniel Rocha Lima").click()
    pag.get_by_role("dialog", name="Excluir usuário").get_by_role("button", name="Excluir usuário").click()
    expect(daniel).to_have_count(0)
    expect(regiao.get_by_role("button", name="Novo usuário")).to_be_focused()
    # Bruno tem peça registrada: o menu não oferece a exclusão.
    regiao.get_by_role("button", name="Mais ações de Bruno Lima Souza").click()
    expect(regiao.get_by_role("menu").get_by_role("menuitem")).to_have_text(["Redefinir senha", "Desativar acesso"])
    pag.keyboard.press("Escape")
    expect(regiao.get_by_role("button", name="Mais ações de Bruno Lima Souza")).to_be_focused()


def conferir_perfil(pag):
    pag.get_by_role("button", name="Perfil de Admin Antigo").click()
    pag.locator("#menu-perfil").get_by_role("link", name="Meu perfil").click()
    assert pag.evaluate("location.hash") == "#perfil"
    expect(pag.get_by_role("heading", name="Meu perfil")).to_be_visible()
    expect(pag.locator(".titulo-pagina p")).to_contain_text("Administrador")
    expect(pag.locator(".nav [aria-current]")).to_have_count(0)
    dados = pag.locator("#form-perfil")
    dados.get_by_label("Nome", exact=True).fill("Ana Administradora")
    dados.get_by_role("button", name="Salvar dados").click()
    expect(pag.get_by_role("button", name="Perfil de Ana Administradora")).to_be_visible()
    expect(pag.locator("#menu-perfil .dados-perfil strong")).to_have_text("Ana Administradora")
    expect(pag.locator(".perfil .avatar")).to_have_text("AA")
    assert db.um("SELECT nome FROM usuarios WHERE id=1")["nome"] == "Ana Administradora"

    senhas = pag.locator("#form-senha")
    atual = senhas.get_by_label("Senha atual", exact=True)
    atual.fill("errada")
    senhas.get_by_label("Nova senha", exact=True).fill("senha-nova-adm")
    senhas.get_by_role("button", name="Trocar senha").click()
    expect(pag.get_by_text("Senha atual incorreta.")).to_be_visible()
    atual.fill("testes")
    senhas.get_by_role("button", name="Mostrar senha atual").click()
    expect(atual).to_have_attribute("type", "text")
    segundo = entrar("adm")                                          # outra sessão do administrador
    senhas.get_by_role("button", name="Trocar senha").click()
    expect(pag.get_by_text("Senha alterada. A outra sessão foi encerrada.")).to_be_visible()
    expect(atual).to_have_value("")
    expect(atual).to_have_attribute("type", "password")
    assert segundo.get("/api/perfil").status_code == 401

    sessoes = pag.locator("#sessoes-perfil")
    expect(sessoes.get_by_role("button", name="Sair dos outros aparelhos")).to_be_disabled()
    entrar("adm", "senha-nova-adm")
    pag.reload()
    expect(sessoes).to_contain_text("Há 2 sessões abertas")
    sessoes.get_by_role("button", name="Sair dos outros aparelhos").click()
    expect(pag.get_by_text("1 sessão encerrada.")).to_be_visible()
    expect(sessoes).to_contain_text("Só este aparelho está conectado.")


def conferir_celular(pag):
    pag.set_viewport_size({"width": 320, "height": 740})
    for rota, pronto in (("#perfil", "#form-senha"), ("#configuracoes/equipe", "#equipe tbody tr")):
        pag.evaluate(f"location.hash = '{rota}'")
        expect(pag.locator(pronto).first).to_be_visible()
        assert pag.evaluate("document.documentElement.scrollWidth <= innerWidth"), rota
    botoes = pag.locator("#equipe .acoes-linha > :is(a, button)")
    assert all(b.bounding_box()["height"] >= 44 for b in botoes.all())          # toque confortável no celular
    pag.get_by_role("button", name="Novo usuário").click()
    caixa = pag.get_by_role("dialog").bounding_box()
    assert caixa["x"] >= 0 and caixa["x"] + caixa["width"] <= 320
    pag.keyboard.press("Escape")
    expect(pag.get_by_role("dialog")).to_have_count(0)


def conferir_usuario_comum(browser, bruno, erros):
    pag = pagina(browser, bruno, erros)
    pag.get_by_role("link", name="Configurações", exact=True).click()
    expect(pag.locator(".nav-secundaria a")).to_have_text(["Tribunais", "Inteligência artificial", "Geração e cálculo"])
    pag.mouse.move(5, 600)
    pag.evaluate("location.hash = '#configuracoes/equipe'")
    expect(pag.locator("#secao-config")).to_have_text("Tribunais")      # a área inicial de Configurações
    expect(pag.get_by_role("region", name="Equipe")).to_have_count(0)
    pag.get_by_role("button", name="Perfil de Bruno Lima Souza").click()
    pag.locator("#menu-perfil").get_by_role("link", name="Meu perfil").click()
    expect(pag.locator(".titulo-pagina p")).to_contain_text("Usuário da equipe")
    expect(pag.locator("#form-perfil").get_by_label("Usuário", exact=True)).to_have_value("bruno")


def main_teste():
    migrar_banco_antigo()
    adm, bruno = testar_equipe_api()
    testar_perfil_api(bruno)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        erros = []
        pag = pagina(browser, adm, erros)
        conferir_equipe(pag)
        conferir_toque(browser, adm, erros)
        conferir_perfil(pag)
        conferir_celular(pag)
        conferir_usuario_comum(browser, bruno, erros)
        assert not erros, erros
        browser.close()
    print("Equipe, Meu perfil, sessões, desativação, migração do banco, listas compactas e celular verificados.")


if __name__ == "__main__":
    main_teste()
