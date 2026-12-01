"""Chat de IA na página do processo, com um `claude` falso que conversa com o servidor MCP de verdade:
conversas privadas, anexos, resposta em tempo real (SSE), ferramentas, peça gerada direto pela mesma geração do
botão das intimações (nova peça, nova versão, recusa e propostas antigas), sessão a partir da geração, sessão perdida, Parar e exclusão.

Uso: VIAJUD_DADOS=/tmp/viajud_teste_chat python3 testes/test_chat.py
"""
import io
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ.setdefault("VIAJUD_DADOS", "/tmp/viajud_teste_chat")
shutil.rmtree(os.environ["VIAJUD_DADOS"], ignore_errors=True)
LOG = Path(os.environ["VIAJUD_DADOS"]) / "chamadas_chat.jsonl"
os.environ["VIAJUD_TESTE_CHAT_LOG"] = str(LOG)

from fastapi.testclient import TestClient  # noqa: E402

from app import analise, chat, db, indices, main, pipeline  # noqa: E402

H = {"X-VIAJUD": "1"}
NUMERO = "0001234-56.2024.8.16.0021"


def chamadas():
    return [json.loads(linha) for linha in LOG.read_text(encoding="utf-8").splitlines()] if LOG.exists() else []


def eventos(c, cid, desde=0):
    lista = []
    with c.stream("GET", f"/api/chat/conversas/{cid}/eventos?desde={desde}") as r:
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream"), r.status_code
        for linha in r.iter_lines():
            if linha.startswith("data: "):
                lista.append(json.loads(linha[6:]))
                if lista[-1]["tipo"] == "fim":
                    break
    return lista


def conversar(c, cid, texto, anexos=()):
    r = c.post(f"/api/chat/conversas/{cid}/mensagens", json={"texto": texto, "anexos": list(anexos)}, headers=H)
    assert r.status_code == 202, r.text
    evs = eventos(c, cid)
    assert evs[-1]["tipo"] == "fim", evs
    return evs, evs[-1]["mensagem"]


def esperar(c, pid, limite=240):
    t0 = time.time()
    while time.time() - t0 < limite:
        d = c.get(f"/api/processos/{pid}").json()
        if d["status"] in ("concluido", "sem_peca", "erro", "cancelado"):
            return d
        time.sleep(1)
    raise AssertionError("tempo esgotado")


def texto_de(msg):
    return "".join(p["texto"] for p in msg["partes"] if p["tipo"] == "texto")


def main_teste():
    with TestClient(main.app) as c, TestClient(main.app) as c2:
        assert c.post("/api/setup", json={"nome": "Vinicius Luconi", "login": "vini", "senha": "123456"},
                      headers=H).is_success
        assert c.post("/api/usuarios", json={"nome": "Érico", "login": "erico", "senha": "abcdef"}, headers=H).is_success
        assert c2.post("/api/login", json={"login": "erico", "senha": "abcdef"}, headers=H).is_success
        c.post("/api/config", json={"claude_caminho": str(RAIZ / "testes" / "claude_falso.py"), "claude_modelo": ""},
               headers=H)
        assert c.get("/api/chat/disponivel").json() == {"ok": True, "motivo": ""}
        t0 = time.time()                       # a geração calcula o débito com os índices baixados na partida
        while time.time() - t0 < 180 and not db.cfg_ler("indices_atualizados_em"):
            time.sleep(2)
        assert indices.serie("taxa_legal"), "índices não foram baixados"

        pipeline.gravar_lista("projudi", [{"numero": NUMERO, "url": "https://projudi.tjpr.jus.br/x",
                                           "intimacoes": [{"evento": "Ato ordinatório", "data_envio": "10/11/2026",
                                                           "ultimo_dia_ciencia": "20/11/2026",
                                                           "linhas": ["Empresa Exemplo x Fulano", "1º JEC"]}]}],
                              [], "1 processo(s)")
        pid = c.get("/api/fila?sistema=projudi").json()["itens"][0]["id"]
        pasta = Path(os.environ["VIAJUD_DADOS"]) / "trabalho" / analise.slug_processo("projudi", NUMERO)
        analise.salvar_pacote({"sistema": "projudi", "numero": NUMERO, "coletado_em": "agora", "intimacoes": [],
                               "cabecalho": "Capa", "eventos": [{"seq": 40, "data": "10/11/2026",
                                                                 "descricao": "Ato ordinatório"}],
                               "documentos": [{"ref": "mov. 30.1", "rotulo": "Sentença", "texto": "Julgo procedente…",
                                               "motivo": "peça-chave"}]}, pasta)
        db.executar("UPDATE processos SET pasta=? WHERE id=?", (str(pasta), pid))

        # ---- conversas são privadas
        conversa = c.post("/api/chat/conversas", json={"processo_id": pid}, headers=H).json()
        cid = conversa["id"]
        assert conversa["titulo"] == chat.TITULO_PADRAO and conversa["mensagens"] == []
        assert c2.get(f"/api/chat/conversas/{cid}").status_code == 404
        assert c2.get(f"/api/chat/conversas?processo={pid}").json()["conversas"] == []
        assert c.post("/api/chat/conversas", json={"processo_id": 999}, headers=H).status_code == 404

        # ---- anexos
        r = c.post(f"/api/chat/conversas/{cid}/anexos", files={"arquivo": ("virus.exe", b"MZ", "application/octet-stream")},
                   headers=H)
        assert r.status_code == 400, r.text
        r = c.post(f"/api/chat/conversas/{cid}/anexos", headers=H,
                   files={"arquivo": ("comprovante.txt", "Comprovante de pagamento parcial: R$ 1.000,00 em 05/11/2026.".encode(),
                                      "text/plain")})
        assert r.status_code == 200, r.text
        anexo = r.json()
        assert anexo["tipo"] == "texto" and anexo["caracteres"] > 20 and anexo["mensagem_id"] is None
        extra = c.post(f"/api/chat/conversas/{cid}/anexos", headers=H,
                       files={"arquivo": ("rascunho.txt", b"descartar", "text/plain")}).json()
        assert c2.delete(f"/api/chat/conversas/{cid}/anexos/{extra['id']}", headers=H).status_code == 404
        assert c.delete(f"/api/chat/conversas/{cid}/anexos/{extra['id']}", headers=H).is_success
        assert [a["id"] for a in c.get(f"/api/chat/conversas/{cid}").json()["pendentes"]] == [anexo["id"]]
        assert c.get(f"/api/chat/conversas/{cid}/anexos/{anexo['id']}").content.startswith(b"Comprovante")

        # ---- primeira mensagem: autos no contexto, ferramentas pelo MCP, texto em tempo real sem duplicar
        evs, msg = conversar(c, cid, "FERRAMENTAS Resuma o processo, por favor.", [anexo["id"]])
        assert any(e["tipo"] == "texto" for e in evs[:-1]) and len([e for e in evs if e["tipo"] == "texto"]) > 1
        rotulos = [e["parte"]["texto"] for e in evs if e["tipo"] == "atividade"]
        assert rotulos == ["Consultando os dados do processo", "Listando os documentos dos autos",
                           "Consultando a análise"], rotulos
        assert texto_de(msg) == f"Processo {NUMERO} (nova), 1 documento(s) nos autos.", texto_de(msg)
        ch = chamadas()
        assert len(ch) == 1 and "--resume" not in ch[0]["args"], ch
        assert ch[0]["cwd"] == str(RAIZ / "motor")
        assert "# Pacote do processo" in ch[0]["prompt"] and "comprovante.txt" in ch[0]["prompt"]
        dirs = [ch[0]["args"][i + 1] for i, a in enumerate(ch[0]["args"]) if a == "--add-dir"]
        assert str(pasta) in dirs and str(chat.pasta_conversa(cid)) in dirs, dirs
        d = c.get(f"/api/chat/conversas/{cid}").json()
        assert d["titulo"] == "FERRAMENTAS Resuma o processo, por favor." and d["pendentes"] == []
        assert [m["papel"] for m in d["mensagens"]] == ["usuario", "assistente"]
        assert db.um("SELECT sessao FROM conversas WHERE id=?", (cid,))["sessao"] == "sessao-chat-1"
        assert not list(chat.PASTA_CHAT.glob("*.json")), "a configuração MCP temporária deveria ter sido apagada"

        # ---- pedido de peça: a geração começa na hora, pela mesma função do botão das intimações
        evs, msg = conversar(c, cid, "PROPOR a peça com o comprovante.txt")
        peca = next(p for p in msg["partes"] if p["tipo"] == "peca")
        assert peca["estado"] == "gerando" and peca["modo"] == "nova_peca" and peca["versao_esperada"] == 1, peca
        assert peca["incluidos"] == [anexo["id"]] and peca["resumo"] == "Pedido de inclusão no SERASAJUD", peca
        assert any(e["tipo"] == "peca" for e in evs)
        assert chamadas()[-1]["args"][chamadas()[-1]["args"].index("--resume") + 1] == "sessao-chat-1"
        d = esperar(c, pid)
        assert d["status"] == "concluido" and d["versao"] == 1, d["mensagem"]
        v1 = next(v for v in d["versoes"] if v["versao"] == 1)
        assert {a["tipo"] for a in v1["arquivos"]} >= {"peca_pdf", "peca_docx"}, v1["arquivos"]
        pdf = next(a for a in v1["arquivos"] if a["tipo"] == "peca_pdf")
        assert c.get("/api/arquivos/" + pdf["caminho"] + "?ver=1").content.startswith(b"%PDF")
        tarefa = (pasta / "tarefa.md").read_text(encoding="utf-8")
        assert "## ORIENTAÇÃO DO USUÁRIO (prevalece)\n\nPedir a inclusão do executado no SERASAJUD." in tarefa
        assert "## DOCUMENTOS ENVIADOS PELO ESCRITÓRIO" in tarefa and "pagamento parcial: R$ 1.000,00" in tarefa
        assert d["bloqueado_por"] == db.um("SELECT id FROM usuarios WHERE login='vini'")["id"]

        # ---- outro usuário: o processo está com o primeiro, a geração não começa e o cartão diz o motivo
        cid2 = c2.post("/api/chat/conversas", json={"processo_id": pid}, headers=H).json()["id"]
        _, msg_b = conversar(c2, cid2, "PROPOR")
        peca_b = next(p for p in msg_b["partes"] if p["tipo"] == "peca")
        assert peca_b["estado"] == "erro" and "trabalhando" in peca_b["erro"], peca_b
        assert "--fork-session" in chamadas()[-1]["args"], chamadas()[-1]["args"]     # parte da sessão da geração
        assert c.get(f"/api/processos/{pid}").json()["versao"] == 1
        _, _ = conversar(c2, cid2, "E agora?")
        assert "A geração da peça não começou" in chamadas()[-1]["prompt"]

        # ---- a IA sabe que a peça foi entregue; o novo pedido vira ajuste de uma nova versão
        evs, msg = conversar(c, cid, "PROPOR uma nova versão")
        assert "A versão 1 da peça foi gerada e entregue" in chamadas()[-1]["prompt"]
        peca2 = next(p for p in msg["partes"] if p["tipo"] == "peca")
        assert peca2["estado"] == "gerando" and peca2["modo"] == "nova_versao" and peca2["versao_esperada"] == 2, peca2
        d = esperar(c, pid)
        assert d["status"] == "concluido" and d["versao"] == 2, d["mensagem"]
        assert "## AJUSTE PEDIDO PELO USUÁRIO NESTA VERSÃO (prevalece)\n\nPedir a inclusão do executado no SERASAJUD." in \
            (pasta / "tarefa.md").read_text(encoding="utf-8")

        # ---- propostas das conversas antigas (antes da geração direta) ainda funcionam pelo cartão
        antiga = {"tipo": "proposta", "id": "antiga1", "orientacao": "x", "modo": "nova_versao", "estado": "pendente"}
        descartavel = {**antiga, "id": "antiga2"}
        db.executar("INSERT INTO mensagens(conversa_id, papel, partes, criado_em) VALUES(?,?,?,?)",
                    (cid, "assistente", db.json_texto([antiga, descartavel]), db.agora()))
        url = f"/api/chat/conversas/{cid}/propostas/antiga1"
        assert c2.post(url + "/gerar", json={"orientacao": "Outra"}, headers=H).status_code == 404
        assert c.post(url + "/gerar", json={"orientacao": "  "}, headers=H).status_code == 400
        r = c.post(url + "/gerar", json={"orientacao": "Acrescentar o pedido de RENAJUD.", "salvar_regra": True}, headers=H)
        assert r.status_code == 200 and r.json()["estado"] == "enviada" and r.json()["versao_esperada"] == 3, r.text
        assert c.post(url + "/gerar", json={"orientacao": "de novo"}, headers=H).status_code == 409
        assert c.post(f"/api/chat/conversas/{cid}/propostas/antiga2/descartar", headers=H).json()["estado"] == "descartada"
        d = esperar(c, pid)
        assert d["versao"] == 3 and d["versoes"][0]["adendo"] == "Acrescentar o pedido de RENAJUD.", d["mensagem"]

        # ---- sessão perdida: recomeça com os autos e a conversa até aqui
        db.executar("UPDATE conversas SET sessao='sessao-perdida' WHERE id=?", (cid,))
        antes = len(chamadas())
        _, msg = conversar(c, cid, "Ainda está aí?")
        novas = chamadas()[antes:]
        assert len(novas) == 2 and "--resume" not in novas[1]["args"], [n["args"] for n in novas]
        assert "## Conversa até aqui" in novas[1]["prompt"] and "FERRAMENTAS Resuma" in novas[1]["prompt"]
        assert texto_de(msg) == "Resposta de teste do chat." and not any(p["tipo"] == "erro" for p in msg["partes"])
        assert db.um("SELECT sessao FROM conversas WHERE id=?", (cid,))["sessao"] == "sessao-chat-1"

        # ---- Parar e uma resposta por vez
        r = c.post(f"/api/chat/conversas/{cid}/mensagens", json={"texto": "DEMORAR"}, headers=H)
        assert r.status_code == 202, r.text
        assert c.post(f"/api/chat/conversas/{cid}/mensagens", json={"texto": "outra"}, headers=H).status_code == 409
        t0 = time.time()
        while time.time() - t0 < 30 and not any(e["tipo"] == "texto" for e in chat.TURNOS[cid].eventos):
            time.sleep(0.2)
        assert c.get(f"/api/chat/conversas/{cid}").json()["em_andamento"] is True
        assert c.post(f"/api/chat/conversas/{cid}/parar", headers=H).json()["parado"] is True
        evs = eventos(c, cid)
        fim = evs[-1]["mensagem"]
        assert fim["partes"][-1] == {"tipo": "aviso", "texto": "Resposta interrompida."}, fim
        assert texto_de(fim).startswith("Analisando")

        # ---- calcular pelo servidor MCP
        mcp = subprocess.Popen([sys.executable, "-X", "utf8", "-m", "app.chat_ferramentas"], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, text=True, cwd=str(RAIZ),
                               env={**os.environ, "PYTHONPATH": str(RAIZ), "VIAJUD_CHAT_PROCESSO": str(pid)})
        pedido = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "calcular", "arguments": {
            "parcelas": [{"descricao": "Condenação", "valor": 5000, "data": "10/03/2024", "juros_desde": "02/04/2024"}]}}}
        saida, _ = mcp.communicate(json.dumps(pedido) + "\n", timeout=60)
        resposta = json.loads(saida.splitlines()[0])["result"]
        assert not resposta.get("isError"), resposta
        assert json.loads(resposta["content"][0]["text"])["total"] > 5000

        # ---- apagar
        assert c2.delete(f"/api/chat/conversas/{cid}", headers=H).status_code == 404
        assert c.delete(f"/api/chat/conversas/{cid}", headers=H).is_success
        assert c.get(f"/api/chat/conversas/{cid}").status_code == 404
        assert not chat.pasta_conversa(cid).exists()
        assert db.todos("SELECT id FROM mensagens WHERE conversa_id=?", (cid,)) == []
        print("ok")


if __name__ == "__main__":
    main_teste()
