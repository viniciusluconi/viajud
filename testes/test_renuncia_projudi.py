"""Renúncia pela interface real do app, em banco temporário e tribunal Playwright simulado.

Uma renúncia por vez: cada intimação tem a própria linha na lista, o próprio botão e a própria confirmação."""
import json
from html import escape
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

from test_protocolo_projudi import DADOS, H, Tribunal, aguardar, db, gerar, main, pipeline, sistemas
from app import renuncia

URL = "/api/fila/projudi/renuncias"
CANCELADA = "AUDIÊNCIA DE CONCILIAÇÃO CANCELADA Cancelada (1 dia útil)"
EXTINCAO = "EXTINTA A EXECUÇÃO OU O CUMPRIMENTO DA SENTENÇA (10 dias úteis)"
ACORDO = "HOMOLOGADO O ACORDO EM EXECUÇÃO OU EM CUMPRIMENTO DE SENTENÇA"
DESISTENCIA = "EXTINTO O PROCESSO POR DESISTÊNCIA"
# Na Mesa, a coluna "Prazo" da audiência é a data, junto ao evento; os autos mostram o evento sem ela.
AUDIENCIA_AUTOS = ("AUDIÊNCIA DE CONCILIAÇÃO DESIGNADA (Agendada para: 08 de abril de 2027 às 16:00, "
                   "em 3º Juizado Especial Cível de Cascavel, Modalidade: Semipresencial)")
AUDIENCIA = AUDIENCIA_AUTOS + " (8 de Abril de 2027)"
# Caso real (0024495-53.2025, 23/11/2026): três alvarás expedidos no mesmo dia, para a mesma parte. O quadro de
# pendências dos autos mostra as três linhas iguais ("EXPEDIDO ALVARÁ DE LEVANTAMENTO", mesma data e prazo).
ALVARAS_AUTOS = [f"EXPEDIDO ALVARÁ DE LEVANTAMENTO Nº Alvará: {n}. Modalidade: Pagamento ao beneficiário "
                 f"(ordem de pagamento/transferência). Válido até: 14/02/2027" for n in ("7244382026", "7244422026", "7244392026")]
ALVARAS = [a + " (1 dia útil)" for a in ALVARAS_AUTOS]
AUTOS = {AUDIENCIA: AUDIENCIA_AUTOS, **dict(zip(ALVARAS, ALVARAS_AUTOS))}
# O quadro de pendências dos autos abrevia o texto do ato; as datas continuam na linha.
QUADRO = {AUDIENCIA: "AUDIÊNCIA DE CONCILIAÇÃO DESIGNADA", **{a: "EXPEDIDO ALVARÁ DE LEVANTAMENTO" for a in ALVARAS}}
SEM_PECA = {"gerar_peca": False, "depende_do_cliente": False, "motivo_sem_peca": "Apenas ciência."}


class TribunalRenuncia(Tribunal):
    def __init__(self, n, eventos):
        super().__init__(f"{n:07d}-11.2025.8.16.0001")
        self.eventos = eventos
        self.ordem = n
        self.abertos = []
        self.enviados = []
        self.confirmacao = "Confirma a Renúncia de Prazo?"
        self.confirmacoes_por_ato = {}
        self.ato_divergente = False
        self.sem_quadro = False
        self.mesma_parte = None
        self.quadro_real = False

    def parte(self, n):
        return self.mesma_parte or super().parte(n)

    def na_mesa(self, n):
        return n not in self.enviados          # depois da renúncia, a intimação sai da Mesa

    def protocolo(self, i):
        return f"012345678901234567890{self.ordem}{i}"

    def linha_quadro(self, j, evento):
        if self.quadro_real:   # formato real do Projudi: sem a parte, com o título do ato abreviado
            return f'<td>Evento de 01/11/2026 - Prazo: 11/11/2026 à 11/11/2026 (1 dias): {escape(QUADRO.get(evento, evento))}</td>'
        return f'<td>{escape(QUADRO.get(evento, evento))} · Parte {j} · 01/11/2026</td>'

    def responder(self, route, casos):
        u = urlsplit(route.request.url)
        i = int(parse_qs(u.query).get("ato", [1])[0])
        if u.path == "/projudi/processo.do":
            rows = []
            for j, evento in enumerate(self.eventos, 1):
                if j not in self.enviados and not self.sem_quadro:
                    descricao = self.linha_quadro(j, evento) if self.lida else ""
                    rows.append(f'<tr><td><a href="/projudi/processo/intimacao.do?ato={j}">Ver Intimação</a></td>{descricao}</tr>')
            if self.quadro_real:
                rows.reverse()
            corpo = (f'<h2>Processo {self.numero}</h2><fieldset id="quadroPendencias"><table>{"".join(rows)}</table></fieldset>')
        elif u.path == "/projudi/processo/intimacao.do":
            if len(self.eventos) > 1 and not self.lida and "ciencia" not in parse_qs(u.query):
                corpo = (f'<p>Existem outras intimações não lidas. Ao abrir esta intimação todas terão seu prazo iniciado.</p>'
                         f'<a href="intimacao.do?ato={i}&ciencia=1">Continuar</a>')
            else:
                self.abertos.append(i)
                self.lida = True
                evento = "OUTRO ATO" if self.ato_divergente else AUTOS.get(self.eventos[i-1], self.eventos[i-1])
                corpo = f"""<form id="intimacaoForm" method="post" action="cumprirIntimacao.do?ato={i}">
                  <table><tr><td>Processo:</td><td>{self.numero}</td></tr>
                  <tr><td>Documento Relativo:</td><td>{escape(evento)} (01/11/2026)</td></tr></table>
                  <input type="button" id="cumprirButton" value="Cumprir Prazo">
                  <input type="button" id="renunciarButton" value="Renunciar Prazo" onclick="renunciarPrazo()">
                  </form><script>function renunciarPrazo(){{if(confirm('{self.confirmacoes_por_ato.get(i, self.confirmacao)}'))document.forms[0].submit()}}</script>"""
        elif u.path == "/projudi/processo/cumprirIntimacao.do":
            assert route.request.method == "POST"
            self.enviados.append(i)
            corpo = ("<script>alert('Resposta indisponível')</script>" if self.sem_recibo else
                     f"<h3>Operação realizada com sucesso. Protocolo: {self.protocolo(i)}</h3>")
        else:
            return super().responder(route, casos)
        assert u.hostname == "projudi.tjpr.jus.br"
        route.fulfill(content_type="text/html; charset=utf-8", body=corpo)


def atos(c, pid):
    return c.get(f"/api/processos/{pid}", headers=H).json()["renuncia_atos"]


def previa(c, pid, k):
    """Prévia da renúncia da intimação na posição k do processo."""
    r = c.post(URL + "/previa", json={"id": pid, "chave": atos(c, pid)[k]["chave"]}, headers=H)
    r.raise_for_status()
    return r.json()


def pedir(c, p):
    return c.post(URL, json={"id": p["id"], "chave": p["chave"], "versao": p["versao"], "assinatura": p["assinatura"],
                             "confirmar": True}, headers=H)


def teste():
    db.iniciar()
    admin, equipe = TestClient(main.app), TestClient(main.app)
    admin.post("/api/setup", json={"nome": "Adm", "login": "adm", "senha": "testes"}, headers=H).raise_for_status()
    admin.post("/api/usuarios", json={"nome": "Equipe", "login": "eq", "senha": "testes"}, headers=H).raise_for_status()
    equipe.post("/api/login", json={"login": "eq", "senha": "testes"}, headers=H).raise_for_status()
    casos = [TribunalRenuncia(n, atos_) for n, atos_ in enumerate((
        [CANCELADA, ACORDO], [EXTINCAO], [DESISTENCIA], [DESISTENCIA], ["INDEFERIDO O PEDIDO"],
        [EXTINCAO], [EXTINCAO], [ACORDO], [DESISTENCIA], [ACORDO, DESISTENCIA], [AUDIENCIA], [CANCELADA, AUDIENCIA],
        list(ALVARAS)), 1)]
    alvaras = casos[12]
    alvaras.mesma_parte, alvaras.quadro_real, alvaras.lida = "TOSCAN DISTRIBUIDORA LTDA", True, True
    nav = sistemas.navegador("projudi")
    nav._simular = lambda: casos[0].iniciar(nav, *casos[1:])
    nav.executar("simular")

    def atualizar_lista():
        pipeline.gravar_lista("projudi", nav.executar("listar", pipeline.opcoes_lista("projudi"))["processos"], [], "ok")

    try:
        atualizar_lista()
        ids = [db.um("SELECT id FROM processos WHERE numero=?", (c.numero,))["id"] for c in casos]
        db.executar("UPDATE processos SET status='sem_peca', assinatura_gerada=assinatura, versao=1, resultado=?",
                    (db.json_texto(SEM_PECA),))
        db.executar("UPDATE processos SET resultado=? WHERE id=?",
                    (db.json_texto({**SEM_PECA, "depende_do_cliente": True}), ids[3]))
        # Análise antiga que não via a renúncia como única providência: hoje basta Sem peça sem depender do cliente.
        db.executar("UPDATE processos SET resultado=? WHERE id=?",
                    (db.json_texto({**SEM_PECA, "somente_renuncia_prazo": False}), ids[5]))
        db.executar("UPDATE processos SET bloqueado_por=1 WHERE id=?", (ids[6],))
        gerar(ids[8], com_calculo=False)
        gerar(ids[9], com_calculo=False)
        arquivos_peca = pipeline.carregar(ids[9])["arquivos"]
        pasta_peca = Path(DADOS.name) / "com-peca"
        pasta_peca.mkdir()
        pacote_peca = pasta_peca / "pacote.json"
        pacote_peca.write_text(pipeline.carregar(ids[9])["dados"], encoding="utf-8")
        db.executar("UPDATE processos SET pasta=? WHERE id=?", (str(pasta_peca), ids[9]))
        # Os alvarás têm a coleta da análise: ela continua valendo depois de cada renúncia.
        pasta = Path(DADOS.name) / "alvaras"
        pasta.mkdir()
        dados = json.loads(db.um("SELECT dados FROM processos WHERE id=?", (ids[12],))["dados"])
        (pasta / "pacote.json").write_text(json.dumps({"intimacoes": dados["intimacoes"]}), encoding="utf-8")
        db.executar("UPDATE processos SET pasta=? WHERE id=?", (str(pasta), ids[12]))
        eid = db.executar("INSERT INTO processos(sistema,numero,status) VALUES('eproc',?,'sem_peca')", (casos[0].numero,))[0]

        # Cada intimação tem a sua chave e a sua situação; nada de pedido com várias intimações.
        assert len(atos(equipe, ids[0])) == 2 and all(a["pode"] for a in atos(equipe, ids[0]))
        assert len(atos(equipe, ids[12])) == 3 and all(a["pode"] for a in atos(equipe, ids[12]))
        assert atos(equipe, ids[3])[0]["pode"]
        pendencia = previa(equipe, ids[3], 0)
        assert pendencia["conferir_cliente"] and pendencia["depende_do_cliente"]
        assert pedir(equipe, pendencia).status_code >= 400
        assert not db.todos("SELECT id FROM renuncias_projudi WHERE processo_id=?", (ids[3],))
        assert "Outro usuário" in previa(equipe, ids[6], 0)["motivo"]
        assert atos(equipe, ids[4])[0]["pode"] and atos(equipe, ids[5])[0]["pode"]
        assert previa(equipe, ids[8], 0)["tem_peca"] and all(a["pode"] for a in atos(equipe, ids[9]))
        chave = atos(equipe, ids[1])[0]["chave"]
        assert "motivo" in equipe.post(URL + "/previa", json={"id": eid, "chave": chave}, headers=H).json()
        assert "não está mais na lista" in equipe.post(URL + "/previa", json={"id": ids[2], "chave": chave}, headers=H).json()["motivo"]
        assert TestClient(main.app).post(URL + "/previa", json={"id": ids[1], "chave": chave}, headers=H).status_code == 401
        assert equipe.post(URL + "/previa", json={"id": ids[1]}, headers=H).status_code == 422
        p1 = previa(equipe, ids[1], 0)
        assert p1["restantes"] == 0 and p1["ato"]["evento"] == EXTINCAO
        corpo = {k: p1[k] for k in ("id", "chave", "versao", "assinatura")}
        assert equipe.post(URL, json={**corpo, "confirmar": True}).status_code == 403
        assert equipe.post(URL, json=corpo, headers=H).status_code == 422          # sem a confirmação
        assert equipe.post(URL, json={**corpo, "atos": [chave, chave], "confirmar": True, "chave": "x"}, headers=H).status_code == 422

        def aplicativo(route):
            req = route.request
            url = urlsplit(req.url)
            if url.hostname != "aplicativo.test":
                return route.abort()
            h = {k:v for k,v in req.headers.items() if k in ("x-viajud", "content-type")}
            resposta = equipe.request(req.method, url.path, params=url.query, headers=h, content=req.post_data_buffer)
            route.fulfill(status=resposta.status_code, content_type=resposta.headers.get("content-type"), body=resposta.content)

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            pag = browser.new_page()
            pag.route("**/*", aplicativo)
            pag.goto("http://aplicativo.test/#intimacoes")
            # Uma linha por intimação: o processo com duas aparece duas vezes, sem o "+1 intimação".
            linhas = pag.locator(f'tr[data-id="{ids[0]}"]')
            expect(linhas).to_have_count(2)
            expect(linhas.nth(0).locator(".ev")).to_have_text(CANCELADA)
            expect(linhas.nth(1).locator(".ev")).to_have_text(ACORDO)
            expect(pag.locator("#tbody .mais")).to_have_count(0)
            expect(linhas.get_by_role("button", name="Renunciar prazo")).to_have_count(2)
            linhas.nth(0).get_by_role("button", name="Renunciar prazo").click()
            modal = pag.get_by_role("dialog")
            expect(modal.locator(".intim")).to_have_count(1)
            expect(modal.locator(".intim .ev")).to_have_text(CANCELADA)
            expect(modal.get_by_text("Este processo tem mais 1 intimação")).to_be_visible()
            expect(modal.get_by_text("o Projudi pode dar ciência também da outra intimação")).to_be_visible()
            expect(modal.get_by_role("button", name="Confirmar renúncia deste prazo")).to_be_visible()
            modal.get_by_role("button", name="Fechar", exact=True).click()
            expect(pag.locator("#pagina-processo")).to_have_count(0)
            # Na página do processo: com duas intimações, cada uma tem o próprio botão na aba Intimações.
            linhas.nth(0).locator(".proc-col").click()
            pag.locator('#proc-cab [data-acao="renunciar"]').click()
            botoes = pag.locator('#pagina-processo [data-acao="renunciar"][data-chave]')
            expect(botoes).to_have_count(2)
            expect(botoes.nth(0)).to_be_focused()
            botoes.nth(1).click()
            expect(modal.locator(".intim .ev")).to_have_text(ACORDO)
            modal.get_by_role("button", name="Fechar", exact=True).click()
            pag.locator("#voltar-lista").click()
            # Na lista e no cabeçalho, a peça continua com Protocolo em destaque e Renunciar em Mais ações.
            com_peca = pag.locator(f'tr[data-id="{ids[9]}"]').first
            expect(com_peca.locator('.acao-principal')).to_have_text('Protocolar')
            com_peca.locator('[data-mais]').click()
            com_peca.get_by_role('menuitem', name='Renunciar prazo').click()
            expect(modal.locator('.intim .ev')).to_have_text(ACORDO)
            expect(modal.get_by_text('A peça gerada ficará disponível para consulta.')).to_be_visible()
            modal.get_by_role('button', name='Fechar', exact=True).click()
            com_peca.locator('a.numero-processo').click()
            cab = pag.locator('#proc-cab')
            expect(cab.locator('[data-acao="protocolar"]')).to_be_visible()
            cab.locator('[data-mais]').click()
            cab.get_by_role('menuitem', name='Escolher o prazo a renunciar').click()
            expect(pag.get_by_role('tab', name='Intimações')).to_have_attribute('aria-selected', 'true')
            expect(pag.locator('#pagina-processo [data-acao="renunciar"][data-chave]')).to_have_count(2)
            pag.locator('#voltar-lista').click()
            assert not db.todos("SELECT id FROM renuncias_projudi")
            assert all(not c.abertos and not c.enviados for c in casos)
            # Sem peça e com pendência do cliente: ação visível, envio protegido por confirmação adicional.
            expect(pag.locator(f'tr[data-id="{ids[4]}"]').get_by_role("button", name="Renunciar prazo")).to_be_visible()
            com_pendencia = pag.locator(f'tr[data-id="{ids[3]}"]').get_by_role("button", name="Renunciar prazo")
            expect(com_pendencia).to_be_visible()
            com_pendencia.click()
            aceite = pag.locator('#renuncia-ciente-pendencia')
            confirmacao = pag.get_by_role('button', name='Confirmar renúncia deste prazo')
            expect(aceite).to_be_visible()
            expect(confirmacao).to_be_disabled()
            aceite.check()
            expect(confirmacao).to_be_enabled()
            aceite.uncheck()
            expect(confirmacao).to_be_disabled()
            pag.keyboard.press('Escape')
            # Sem renúncia em lote: a seleção não oferece a renúncia.
            pag.locator(f'input[data-sel="{ids[0]}"]').first.check()
            expect(pag.locator(f'tr[data-id="{ids[0]}"] input[data-sel]').nth(1)).to_be_checked()
            expect(pag.locator('#barra-sel')).to_be_visible()
            expect(pag.locator('[data-lote=renunciar]')).to_have_count(0)
            pag.locator('[data-lote=limpar]').click()
            # Primeira renúncia do processo com duas intimações pendentes, pela tela.
            linhas.nth(0).get_by_role("button", name="Renunciar prazo").click()
            with pag.expect_response(lambda r: urlsplit(r.url).path == URL) as resp:
                modal.get_by_role("button", name="Confirmar renúncia deste prazo").click()
            assert resp.value.status == 202
            d = aguardar(equipe, f"/api/processos/{ids[0]}")
            assert [a["estado"] for a in d["renuncia_atos"]] == ["cumprido", None], (d["mensagem"], d["renuncias"])
            assert casos[0].enviados == [1] and d["recibos_renuncia"] == [casos[0].protocolo(1)]
            assert d["estado_renuncia"] == "parcial" and d["renuncia_atos"][1]["pode"]
            pag.reload()
            # A intimação com o prazo renunciado sai da lista; a outra continua, com a própria renúncia.
            expect(linhas).to_have_count(1)
            expect(linhas.get_by_text("Prazo renunciado", exact=True)).to_have_count(0)
            expect(linhas.get_by_role("button", name="Renunciar prazo")).to_be_visible()
            expect(linhas.get_by_text("Protocolo ", exact=False)).to_have_count(0)
            fila = equipe.get("/api/fila?sistema=projudi").json()["itens"]
            restante = next(i for i in fila if i["id"] == ids[0])
            assert len(restante["intimacoes"]) == len(restante["renuncia_atos"]) == 1
            assert restante["renuncia_atos"][0]["chave"] == d["renuncia_atos"][1]["chave"]
            assert restante["renuncia_atos"][0]["pode"] and not restante["estado_renuncia"]
            # Segunda renúncia, pela página do processo (a intimação já foi aberta na primeira).
            linhas.nth(0).locator(".proc-col").click()
            pag.get_by_role("tab", name="Intimações").click()
            pagina = pag.locator("#pagina-processo")
            expect(pagina.locator(".renuncia-intim").get_by_text("Protocolo " + casos[0].protocolo(1), exact=True)).to_be_visible()
            expect(pagina.locator('[data-acao="renunciar"][data-chave]')).to_have_count(1)
            pagina.locator('[data-acao="renunciar"][data-chave]').click()
            expect(modal.get_by_text("o Projudi pode dar ciência")).to_have_count(0)
            modal.get_by_role("button", name="Confirmar renúncia deste prazo").click()
            d = aguardar(equipe, f"/api/processos/{ids[0]}")
            assert d["estado_renuncia"] == "cumprido" and casos[0].enviados == [1, 2], (d["mensagem"], d["renuncias"])
            pag.locator("#voltar-lista").click()
            expect(pag.locator("#tbody tr").first).to_be_visible()
            expect(linhas).to_have_count(0)                 # todos os prazos renunciados: o processo sai da lista
            assert all(i["id"] != ids[0] for i in equipe.get("/api/fila?sistema=projudi").json()["itens"])
            browser.close()

        def enviar(i, k=0):
            p = previa(equipe, ids[i], k)
            assert "motivo" not in p, p
            assert pedir(equipe, p).status_code == 202
            return aguardar(equipe, f"/api/processos/{ids[i]}")

        assert enviar(1)["estado_renuncia"] == "cumprido" and casos[1].enviados == [1]
        assert "já foi renunciado" in previa(equipe, ids[1], 0)["motivo"]
        casos[2].ato_divergente = True
        d = enviar(2)
        assert d["estado_renuncia"] == "falhou" and not casos[2].enviados
        casos[7].confirmacao = "Confirma o cancelamento da postagem?"
        d = enviar(7)
        assert d["estado_renuncia"] == "falhou" and not casos[7].enviados
        casos[8].sem_recibo = True
        d = enviar(8)
        assert d["status"] == "concluido" and d["estado_renuncia"] == "incerto" and casos[8].enviados == [1]
        assert "motivo" in previa(equipe, ids[8], 0)
        rid = d["renuncias"][0]["id"]
        db.executar("UPDATE renuncias_projudi SET estado='enviando' WHERE id=?", (rid,))
        db.executar("UPDATE processos SET status='protocolando' WHERE id=?", (ids[8],))
        renuncia.recuperar()
        assert db.um("SELECT estado FROM renuncias_projudi WHERE id=?", (rid,))["estado"] == "incerto"
        assert pipeline.carregar(ids[8])["status"] == "concluido"
        url = f"/api/processos/{ids[8]}/renuncias/{rid}/conferir"
        equipe.post(url, json={"confirmacao": "Operação realizada com sucesso. Protocolo: "+casos[8].protocolo(1)}, headers=H).raise_for_status()
        assert "motivo" in previa(equipe, ids[8], 0) and casos[8].enviados == [1]
        # Uma por vez em cada processo: com a renúncia de um prazo em andamento, o outro espera.
        parcial = casos[9]
        a1, a2 = atos(equipe, ids[9])
        db.executar("INSERT INTO renuncias_projudi(processo_id,chave,assinatura,versao,ato,usuario_id,estado,mensagem,"
                    "atualizado_em) VALUES(?,?,'x',1,'{}',2,'preparando','',?)", (ids[9], a1["chave"], db.agora()))
        assert "Aguarde o término" in previa(equipe, ids[9], 1)["motivo"]
        db.executar("DELETE FROM renuncias_projudi WHERE processo_id=?", (ids[9],))
        parcial.eventos.append("Nova intimação com outro prazo")
        assert enviar(9)["estado_renuncia"] == "falhou" and not parcial.abertos
        parcial.eventos.pop()
        parcial.confirmacoes_por_ato[2] = "Confirma outra operação?"
        d = enviar(9, 0)
        assert parcial.enviados == [1] and d["recibos_renuncia"] == [parcial.protocolo(1)] and d["pode_renunciar"]
        assert d["status"] == "concluido" and pipeline.carregar(ids[9])["arquivos"] == arquivos_peca
        d = enviar(9, 1)
        assert d["renuncia_atos"][1]["estado"] == "falhou" and parcial.enviados == [1]
        assert d["status"] == "concluido" and pipeline.carregar(ids[9])["arquivos"] == arquivos_peca
        atualizar_lista()
        d = equipe.get(f"/api/processos/{ids[9]}", headers=H).json()
        assert d["analise_atual"] and d["renuncia_na_versao"] and len(d["renuncia_atos"]) == 1 and d["pode_renunciar"]
        previa_protocolo = equipe.post("/api/fila/projudi/protocolos/previa", json={"ids": [ids[9]]}, headers=H)
        previa_protocolo.raise_for_status()
        assert "Esta versão da peça abrange um prazo renunciado" in previa_protocolo.json()["itens"][0]["motivo"]
        gerar(ids[9], com_calculo=False)
        previa_protocolo = equipe.post("/api/fila/projudi/protocolos/previa", json={"ids": [ids[9]]}, headers=H)
        previa_protocolo.raise_for_status()
        assert "A coleta utilizada diverge" in previa_protocolo.json()["itens"][0]["motivo"]
        pacote_peca.write_text(pipeline.carregar(ids[9])["dados"], encoding="utf-8")
        previa_protocolo = equipe.post("/api/fila/projudi/protocolos/previa", json={"ids": [ids[9]]}, headers=H)
        previa_protocolo.raise_for_status()
        assert previa_protocolo.json()["itens"][0]["intimacoes"] == 1
        # Audiência já aberta (aguardando cumprimento): o prazo da Mesa é uma data e os autos não a repetem.
        assert renuncia.rubrica_evento(AUDIENCIA) == renuncia.rubrica_evento(AUDIENCIA_AUTOS)
        casos[10].lida = True
        d = enviar(10)
        assert d["estado_renuncia"] == "cumprido", (d["mensagem"], d["renuncias"])
        assert casos[10].enviados == [1] and d["recibos_renuncia"] == [casos[10].protocolo(1)]
        # Duas pendentes, com a audiência: renuncia só a audiência. A ciência conjunta abre as duas, e a busca pelo
        # ato acha a audiência nos autos; a outra fica para o próprio pedido.
        d = enviar(11, 1)
        assert d["renuncia_atos"][1]["estado"] == "cumprido", (d["mensagem"], d["renuncias"])
        assert casos[11].enviados == [2] and d["renuncia_atos"][0]["pode"]
        assert enviar(11, 0)["estado_renuncia"] == "cumprido" and casos[11].enviados == [2, 1]
        # Sem a intimação no quadro, nada é aberto e o quadro fica guardado no diagnóstico do servidor.
        casos[2].ato_divergente, casos[2].lida, casos[2].sem_quadro = False, True, True
        abertos = list(casos[2].abertos)
        d = enviar(2)
        assert d["estado_renuncia"] == "falhou" and "quadro de pendências" in d["mensagem"] and casos[2].abertos == abertos
        from app.config import DIAGNOSTICO
        guardados = list(DIAGNOSTICO.glob("projudi_*_quadro.html"))
        assert len(guardados) == 1 and "quadroPendencias" in guardados[0].read_text()
        parcial.confirmacoes_por_ato.clear()
        assert enviar(9, 0)["estado_renuncia"] == "cumprido" and parcial.enviados == [1, 2]

        # Três alvarás iguais no quadro (caso real): uma renúncia por vez, cada uma no alvará certo.
        assert [a["evento"] for a in dados["intimacoes"]] == ALVARAS
        alvaras.ato_divergente = True                   # nenhuma intimação aberta corresponde: nada é renunciado
        d = enviar(12, 1)
        assert d["renuncia_atos"][1]["estado"] == "falhou" and "Nenhuma das intimações" in d["mensagem"]
        assert not alvaras.enviados and sorted(alvaras.abertos) == [1, 2, 3]
        assert list(DIAGNOSTICO.glob("projudi_*_intimacao.html"))
        alvaras.ato_divergente, alvaras.abertos = False, []
        d = enviar(12, 1)                               # o segundo alvará: o quadro (invertido) abre o 3º e depois o 2º
        assert d["renuncia_atos"][1]["estado"] == "cumprido", (d["mensagem"], d["renuncias"])
        assert alvaras.enviados == [2] and alvaras.abertos == [3, 2]
        assert d["recibos_renuncia"] == [alvaras.protocolo(2)]
        # O Projudi tira da Mesa a intimação renunciada. A análise continua valendo para as outras duas: sem
        # "Nova intimação" e sem nova análise para renunciar a próxima.
        atualizar_lista()
        d = equipe.get(f"/api/processos/{ids[12]}", headers=H).json()
        assert [a["evento"] for a in d["intimacoes"]] == [ALVARAS[0], ALVARAS[2]]
        assert d["analise_atual"] and not d["nova_intimacao"] and all(a["pode"] for a in d["renuncia_atos"])
        alvaras.abertos = []
        d = enviar(12, 1)                               # o terceiro alvará é a primeira linha do quadro
        assert alvaras.enviados == [2, 3] and alvaras.abertos == [3], (d["mensagem"], d["renuncias"])
        d = enviar(12, 0)                               # o primeiro, sem atualizar a lista antes
        assert alvaras.enviados == [2, 3, 1] and d["estado_renuncia"] == "cumprido", (d["mensagem"], d["renuncias"])
        atualizar_lista()
        assert not db.um("SELECT presente FROM processos WHERE id=?", (ids[12],))["presente"]

        # Uma intimação nova continua exigindo nova análise.
        lista = nav.executar("listar", pipeline.opcoes_lista("projudi"))["processos"]
        novo = next(p for p in lista if p["numero"] == casos[4].numero)
        novo = {**novo, "intimacoes": [*novo["intimacoes"], {**novo["intimacoes"][0], "data_envio": "02/11/2026"}]}
        pipeline.gravar_lista("projudi", [novo], [], "ok", marcar_ausentes=False)
        d = equipe.get(f"/api/processos/{ids[4]}", headers=H).json()
        assert d["nova_intimacao"] and not d["pode_renunciar"] and not any(a["pode"] for a in d["renuncia_atos"])
    finally:
        nav.executar("sair")
    print("Renúncia Projudi: uma intimação por vez, linhas por intimação, alvarás iguais no quadro, recibos e recuperação verificados.")


if __name__ == "__main__":
    teste()
