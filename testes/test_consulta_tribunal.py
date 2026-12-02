"""Consulta ao tribunal pelo chat (fase 3), de ponta a ponta: servidor real (uvicorn), `claude` falso que chama a
ferramenta consultar_tribunal pelo MCP, rota interna com o token da resposta, fila do navegador e o eproc simulado no
Chromium. Confere: andamentos lidos sem baixar documentos e sem gravar no processo, eventos novos desde a última
coleta, registro da consulta, limite por hora, login suspenso e processo fora do Viajud pela pesquisa rápida.

Uso: python3 testes/test_consulta_tribunal.py (pela bateria: sudo bash testes/rodar.sh test_consulta_tribunal)
"""
import json
import os
import socket
import sys
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
NUMERO = "0001234-56.2024.8.16.0021"
FORA = "0005555-11.2025.8.16.0001"
H = {"X-VIAJUD": "1"}


def porta_livre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def pagina_processo(numero, eventos):
    linhas = "".join(f"<tr><td>{seq}</td><td>{data}</td><td>{desc}</td><td>Juízo</td>"
                     f'<td><a href="?acao=acessar_documento&doc=D{seq}">DESPADEC{seq}</a></td></tr>'
                     for seq, data, desc in eventos)
    return (f"<title>{numero}</title><table><tr><th>Evento</th><th>Data</th><th>Descrição</th><th>Usuário</th>"
            f"<th>Documentos</th></tr>{linhas}</table>")


PESQUISA = ('<form action="controlador.php?acao=processo_pesquisa_rapida" method="post">'
            '<input name="txtNumProcessoPesquisaRapida" placeholder="Nº de processo"></form>')


def main_teste():
    with TemporaryDirectory() as dados:
        os.environ["VIAJUD_DADOS"] = dados
        os.environ["VIAJUD_TESTE_CHAT_LOG"] = str(Path(dados) / "chamadas.jsonl")
        import httpx
        import uvicorn
        from app import chat, cripto, db, main, pipeline, sistemas

        db.iniciar()
        db.cfg_gravar("coleta_modo", "documentos")
        db.cfg_gravar("lista_auto_min", "0")                 # sem leitura automática da lista durante o teste
        db.cfg_gravar("eproc_url_login", "https://sso.tjpr.jus.br/login-teste")
        cripto.segredo_gravar("eproc_usuario", "usuario-teste")
        cripto.segredo_gravar("eproc_senha", "senha-teste")
        nav = sistemas.navegador("eproc")
        eventos = [(5, "12/11/2026", "Despacho")]
        documentos_abertos = []
        inesperadas = []

        def responder(route):
            req = route.request
            url = urlsplit(req.url)
            qs = parse_qs(url.query)
            acao = qs.get("acao", [""])[0]
            if url.hostname == "sso.tjpr.jus.br" and url.path == "/login-teste":
                corpo = """<form id="kc-form-login" method="post" action="https://eproc1g.tjpr.jus.br/eproc/controlador.php?acao=login_teste">
                    <input name="username"><input type="password" name="password" hidden autocomplete="one-time-code">
                    <input id="password" type="text" hidden oninput="this.form.querySelector('input[type=password]').value=this.value">
                    <input type="submit" value="Entrar"></form>
                    <script>setTimeout(() => document.querySelector('#password').hidden = false, 650)</script>"""
            elif url.hostname != sistemas.HOSTS["eproc"]:
                inesperadas.append(url.hostname)
                return route.abort()
            elif acao == "login_teste":
                corpo = f"""<select id="selInfraUnidades"></select>{PESQUISA}
                    <a href="?acao=citacao_intimacao_prazo_aberto_listar&amp;vence_hoje=1">Vence hoje</a>
                    <script>setTimeout(() => {{
                      const link = document.createElement('a');
                      link.href = '?acao=citacao_intimacao_prazo_aberto_listar';
                      link.textContent = 'Processos com prazo em aberto'; document.body.append(link);
                    }}, 600)</script>"""
            elif acao == "citacao_intimacao_prazo_aberto_listar":
                if "vence_hoje" in qs:
                    return route.fulfill(content_type="text/html", body="<p>Nenhum registro encontrado</p>")
                corpo = f'{PESQUISA}<table><tr><td><a href="?acao=processo_selecionar">{NUMERO}</a></td></tr></table>'
            elif acao == "processo_selecionar":
                corpo = pagina_processo(NUMERO, eventos)
            elif acao == "processo_pesquisa_rapida":
                numero = parse_qs(req.post_data or "").get("txtNumProcessoPesquisaRapida", [""])[0]
                if numero != FORA.replace("-", "").replace(".", ""):
                    inesperadas.append(f"pesquisa {numero}")
                    return route.fulfill(content_type="text/html", body="<p>Nenhum processo encontrado</p>")
                corpo = pagina_processo(FORA, [(1, "01/10/2025", "Distribuição"), (2, "03/10/2025", "Citação")])
            elif acao == "acessar_documento":
                documentos_abertos.append(qs.get("doc", [""])[0])
                corpo = "<article><p>Despacho de teste. Intime-se.</p></article>"
            elif acao == "acessar_documento_implementacao":
                corpo = "<article><p>Despacho de teste. Intime-se.</p></article>"
            else:
                inesperadas.append(acao)
                return route.fulfill(status=404)
            route.fulfill(content_type="text/html; charset=utf-8", body=corpo)

        def simular():
            nav._abrir()
            nav.ctx.route("**/*", responder)

        nav._simular = simular
        porta = porta_livre()
        servidor = uvicorn.Server(uvicorn.Config(main.app, host="127.0.0.1", port=porta, log_level="warning"))
        threading.Thread(target=servidor.run, daemon=True).start()
        t0 = time.time()
        while not servidor.started and time.time() - t0 < 30:
            time.sleep(0.2)
        assert servidor.started, "o servidor não subiu"
        try:
            nav.executar("simular")
            lista = nav.executar("listar")
            pipeline.gravar_lista("eproc", lista["processos"], lista["avisos"], "teste")
            pid = pipeline.listar_fila("eproc")[0]["id"]
            c = httpx.Client(base_url=f"http://127.0.0.1:{porta}", headers=H, timeout=600)
            assert c.post("/api/setup", json={"nome": "Teste", "login": "teste", "senha": "123456"}).is_success
            c.post("/api/config", json={"claude_caminho": str(RAIZ / "testes" / "claude_falso.py"), "claude_modelo": ""})
            # Autos baixados uma vez (evento 5); depois o tribunal publica o evento 6.
            assert c.post("/api/processar", json={"ids": [pid], "modo": "coletar"}).json()["enfileirados"]
            t0 = time.time()
            while c.get(f"/api/processos/{pid}").json()["status"] != "coletado" and time.time() - t0 < 300:
                time.sleep(1)
            antes = c.get(f"/api/processos/{pid}").json()
            assert antes["status"] == "coletado", antes["mensagem"]
            eventos.insert(0, (6, "20/11/2026", "Juntada de petição"))
            documentos_abertos.clear()

            def perguntar(cid, texto, mencoes=()):
                r = c.post(f"/api/chat/conversas/{cid}/mensagens", json={"texto": texto, "mencoes": list(mencoes)})
                assert r.status_code == 202, r.text
                evs = []
                with c.stream("GET", f"/api/chat/conversas/{cid}/eventos") as resp:
                    for linha in resp.iter_lines():
                        if linha.startswith("data: "):
                            evs.append(json.loads(linha[6:]))
                            if evs[-1]["tipo"] == "fim":
                                break
                msg = evs[-1]["mensagem"]
                return evs, "".join(p["texto"] for p in msg["partes"] if p["tipo"] == "texto")

            # ---- consulta pelo chat geral, para o processo citado com @
            gid = c.post("/api/chat/conversas", json={"processo_id": None}).json()["id"]
            evs, texto = perguntar(gid, f"TRIBUNAL: saiu algo novo em @{NUMERO}?", [{"tipo": "processo", "id": pid}])
            assert texto == "Consulta: 2 evento(s); novos: [6].", (texto, evs)
            assert any(e["tipo"] == "atividade" and e["parte"]["texto"] == f"Consultando o eproc ({NUMERO})" for e in evs), evs
            assert documentos_abertos == [], documentos_abertos          # só os andamentos, sem documentos
            depois = c.get(f"/api/processos/{pid}").json()
            assert depois["coleta"] == antes["coleta"] and depois["status"] == "coletado"     # nada gravado no processo
            registro = db.todos("SELECT * FROM consultas_tribunal")
            assert len(registro) == 1 and registro[0]["estado"] == "ok" and registro[0]["processo_id"] == pid, registro
            assert registro[0]["conversa_id"] == gid and registro[0]["tipo"] == "consulta"

            # ---- chat do processo: a consulta vale para o processo da conversa
            cid = c.post("/api/chat/conversas", json={"processo_id": pid}).json()["id"]
            _, texto = perguntar(cid, "TRIBUNAL")
            assert texto.startswith("Consulta: 2 evento(s)"), texto

            # ---- limite por hora
            c.post("/api/config", json={"chat_consultas_hora": "2"})
            _, texto = perguntar(cid, "TRIBUNAL de novo")
            assert "limite de 2 consultas por hora" in texto, texto
            assert len(db.todos("SELECT * FROM consultas_tribunal")) == 2

            # ---- processo fora do Viajud (eproc): pesquisa rápida do cabeçalho, sem gravar nada
            db.executar("DELETE FROM consultas_tribunal")
            usuario = db.um("SELECT * FROM usuarios")
            from app import consulta_tribunal
            r = consulta_tribunal.consultar(usuario, None, FORA, "eproc")
            assert r["processo_no_viajud"] is None and r["total_de_eventos"] == 2, r
            assert r["eventos_novos_desde_a_ultima_coleta"] == "sem coleta anterior no Viajud para comparar"
            assert not db.um("SELECT id FROM processos WHERE numero=?", (FORA,))
            try:
                consulta_tribunal.consultar(usuario, None, FORA, "projudi")
            except consulta_tribunal.Erro as e:
                assert "No Projudi" in str(e), e
            else:
                raise AssertionError("Projudi fora do Viajud aceito")

            # ---- login suspenso: nada roda
            nav.falha_login = {"tipo": "credenciais", "mensagem": "Senha recusada", "desde": time.time(), "ate": None}
            try:
                consulta_tribunal.consultar(usuario, None, str(pid))
            except consulta_tribunal.Erro as e:
                assert "está parado" in str(e) and "Senha recusada" in str(e), e
            else:
                raise AssertionError("consulta com o login suspenso")
            nav.falha_login = None
            assert len(db.todos("SELECT * FROM consultas_tribunal")) == 1
            assert not chat.TURNOS or all(t.fim for t in chat.TURNOS.values())
            assert not inesperadas, inesperadas
        finally:
            nav.executar("sair")
            servidor.should_exit = True
    print("Consulta ao tribunal pelo chat verificada.")


if __name__ == "__main__":
    main_teste()
