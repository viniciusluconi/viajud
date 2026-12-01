"""Correções da revisão de 22/11/2026: cancelamento sem processar duas vezes, prazo correndo, lista incompleta,
resposta malformada da IA, conferência pelo número, configurações inválidas, documentos do Projudi e fila do navegador.

PLAYWRIGHT_BROWSERS_PATH=/opt/viajud/ms-playwright ../venv/bin/python testes/test_revisao.py
"""
import json
import os
import sys
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
DADOS = TemporaryDirectory()
os.environ["VIAJUD_DADOS"] = DADOS.name

from fastapi.testclient import TestClient  # noqa: E402

from app import analise, db, main, pipeline, sistemas  # noqa: E402
from app.config import TRABALHO  # noqa: E402
from app.projudi_protocolo import numero_conferido  # noqa: E402

H = {"X-VIAJUD": "1"}
NUM = "0001111-22.2026.8.16.0001"


def preparar():
    db.iniciar()
    adm = TestClient(main.app)
    adm.post("/api/setup", json={"nome": "Adm", "login": "adm", "senha": "testes"}, headers=H).raise_for_status()
    return adm, adm.get("/api/estado-inicial").json()["usuario"]


def testar_cancelamento(usuario):
    pipeline.gravar_lista("projudi", [{"numero": NUM, "intimacoes": [{"evento": "Despacho"}]}], [], "ok")
    pid = pipeline.listar_fila("projudi")[0]["id"]
    fila = pipeline.FILA_COLETA["projudi"]
    while not fila.empty():
        fila.get_nowait()
    assert pipeline.processar([pid], "coletar", usuario)["enfileirados"]
    antigo = fila.get_nowait()
    pipeline.cancelar(pid, usuario)
    assert pipeline.carregar(pid)["status"] == "cancelado"
    assert pipeline.processar([pid], "coletar", usuario)["enfileirados"]
    novo = fila.get_nowait()
    assert antigo["pedido"] != novo["pedido"]
    # O job cancelado que ainda estava na fila não roda: não mexe na situação nem coleta a pasta.
    chamado = []
    original = sistemas.navegador
    sistemas.navegador = lambda s: chamado.append(s)
    try:
        pipeline._coletar(antigo)
    finally:
        sistemas.navegador = original
    assert pipeline.carregar(pid)["status"] == "na_fila" and chamado == ["projudi"]
    assert not pipeline._pedido_vale(antigo) and pipeline._pedido_vale(novo)
    # Cancelar com o processo já em andamento só registra o pedido; a etapa para no próximo ponto de parada.
    db.executar("UPDATE processos SET status='coletando' WHERE id=?", (pid,))
    pipeline.cancelar(pid, usuario)
    assert pipeline.carregar(pid)["status"] == "coletando"
    assert "Cancelamento pedido" in pipeline.carregar(pid)["mensagem"]
    assert pipeline._cancelado(novo) and pipeline.carregar(pid)["status"] == "cancelado"
    return pid


def testar_listas_e_prazo(pid, usuario):
    outro = "0002222-33.2026.8.16.0001"
    pipeline.gravar_lista("projudi", [{"numero": NUM, "intimacoes": [{"evento": "Despacho"}]},
                                      {"numero": outro, "intimacoes": [{"evento": "Decisão"}]}], [], "ok")
    # Leitura incompleta: quem não apareceu continua na lista.
    pipeline.gravar_lista("projudi", [{"numero": outro, "intimacoes": [{"evento": "Decisão"}]}], ["lidas 1 de 2"], "1",
                          marcar_ausentes=False)
    assert pipeline.carregar(pid)["presente"] == 1
    pipeline.gravar_lista("projudi", [{"numero": outro, "intimacoes": [{"evento": "Decisão"}]}], [], "1")
    assert pipeline.carregar(pid)["presente"] == 0
    db.executar("UPDATE processos SET bloqueado_por=NULL, status='concluido' WHERE id=?", (pid,))   # livre e fora da Mesa
    assert NUM not in {i["numero"] for i in pipeline.listar_fila("projudi")}
    # Intimação aberta pelo app e protocolo que falhou depois: o prazo corre. A fila reproduz o tribunal (no Projudi, o
    # processo aparece em Aguardando cumprimento); fora da lista do tribunal, ele não aparece, mas o aviso continua.
    r = pipeline.carregar(pid)
    db.executar("INSERT INTO protocolos_projudi(processo_id, assinatura, versao, usuario_id, titular, digital, tipo, estado, "
                "ciencia, mensagem, atualizado_em) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (pid, r["assinatura"], 1, usuario["id"], "T", "d", "manifestacao", "falhou", 1, "Falhou.", db.agora()))
    assert NUM not in {i["numero"] for i in pipeline.listar_fila("projudi")}
    assert pipeline.detalhe(pid)["prazo_correndo"]
    assert pipeline.estado_listas()["projudi"]["total"] == 1
    pipeline.gravar_lista("projudi", [{"numero": NUM, "intimacoes": [{"evento": "Despacho", "situacao": "cumprimento"}]},
                                      {"numero": outro, "intimacoes": [{"evento": "Decisão"}]}], [], "ok")
    item = next(i for i in pipeline.listar_fila("projudi") if i["id"] == pid)
    assert item["prazo_correndo"] and pipeline.estado_listas()["projudi"]["total"] == 2


def testar_resultado_malformado(pid):
    res = {"providencia": ["Pedir RENAJUD"], "regra_sugerida": ["a", "b"], "riscos": "Um risco", "prazo": "amanhã",
           "calculo": "não se aplica", "mensagem_cliente": None, "gerar_peca": False}
    normal = pipeline.normalizar_resultado(dict(res))
    assert normal["providencia"] == "Pedir RENAJUD" and normal["regra_sugerida"] == "a; b"
    assert normal["riscos"] == ["Um risco"] and normal["prazo"] == {} and normal["calculo"] == {}
    # Mesmo um resultado antigo malformado no banco não derruba a lista da equipe.
    db.executar("UPDATE processos SET resultado=? WHERE id=?", (json.dumps(res), pid))
    item = next(i for i in pipeline.listar_fila("projudi") if i["id"] == pid)
    assert item["resumo"]["providencia"] == "" and item["resumo"]["tem_regra_sugerida"] is False


def testar_conferencia_e_config(adm):
    assert numero_conferido("086400512720261120085729") == "086400512720261120085729"
    assert numero_conferido("Operação realizada com sucesso. Protocolo: 123") == "123"
    assert numero_conferido("Protocolo nº 0864005127") == "0864005127"
    assert numero_conferido("0001234-56.2024.8.16.0021") is None and numero_conferido("sem confirmação") is None
    assert sistemas.RE_RECUSA.search("CPF/CNPJ ou senha inválidos.")
    assert sistemas.RE_RECUSA.search("Login ou senha incorretos.")
    assert sistemas.RE_RECUSA.search("Nome de usuário ou senha inválidos.")
    for chave, valor in [("analises_simultaneas", "1.5"), ("max_docs", "100"), ("tentativas_gerador", "x"),
                         ("projudi_sociedade", "2")]:
        assert adm.post("/api/config", json={chave: valor}, headers=H).status_code == 400, chave
    assert adm.post("/api/config", json={"analises_simultaneas": "3"}, headers=H).is_success
    db.cfg_gravar("max_docs", "1,5")                         # valor inválido gravado por versão antiga
    assert db.cfg_int("max_docs", 20, 5, 40) == 20
    db.cfg_gravar("max_docs", "99")
    assert db.cfg_int("max_docs", 20, 5, 40) == 40


def testar_documentos_projudi(adm, pid):
    pasta = TRABALHO / "projudi_teste"
    analise.salvar_pacote({"sistema": "projudi", "numero": NUM, "intimacoes": [], "eventos": [],
                           "documentos": [{"ref": "mov. 1.1", "rotulo": "Petição", "texto": "Texto da petição.",
                                           "motivo": "peça-chave"}]}, pasta)
    db.executar("UPDATE processos SET pasta=? WHERE id=?", (str(pasta), pid))
    doc = pipeline.detalhe(pid)["coleta"]["documentos"][0]
    assert doc["arquivo"], doc
    r = adm.get(f"/api/processos/{pid}/documentos/{doc['arquivo']}")
    assert r.status_code == 200 and "Texto da petição." in r.text
    assert adm.get(f"/api/processos/{pid}/documentos/outro.txt").status_code == 404
    assert adm.get(f"/api/processos/{pid}/documentos/..%2Fpacote.json").status_code == 404
    # Uma nova coleta começa apagando o pacote antigo: um estado parcial não parece coleta válida.
    (pasta / "documentos" / "extra.txt").write_text("x", encoding="utf-8")
    try:
        analise.salvar_pacote({"documentos": [{"ref": "mov. 2.1", "rotulo": "X", "texto": "y"}]}, pasta,
                              progresso=lambda t: (_ for _ in ()).throw(RuntimeError("parou")))
    except RuntimeError:
        pass
    assert not (pasta / "pacote.json").exists() and not (pasta / "pacote.md").exists()


def testar_fila_do_navegador():
    nav = sistemas.Navegador("projudi")
    ordem, liberar = [], threading.Event()
    nav._bloquear = lambda: liberar.wait(10)
    nav._coletar = lambda *a, **k: ordem.append("coletar")
    nav._protocolar = lambda *a, **k: ordem.append("protocolar")
    nav._listar = lambda *a, **k: ordem.append("listar")
    mensagens = []
    nav._avisar = lambda: nav._progresso("etapa")
    nav.agendar("bloquear")
    c = nav.agendar("coletar", {})
    p = nav.agendar("protocolar", 1)
    try:
        nav.executar("listar", timeout=0.3)           # ninguém espera mais: o pedido sai da fila
        raise AssertionError("deveria esgotar o tempo")
    except TimeoutError:
        pass
    liberar.set()
    c.result(10)
    p.result(10)
    nav.executar("avisar", progresso=mensagens.append, timeout=10)
    time.sleep(0.2)
    assert ordem == ["protocolar", "coletar"], ordem      # protocolo passa à frente da coleta; a lista expirou
    assert mensagens == ["etapa"] and nav.ao_progresso is None


def main_teste():
    adm, usuario = preparar()
    pid = testar_cancelamento(usuario)
    testar_listas_e_prazo(pid, usuario)
    testar_resultado_malformado(pid)
    testar_conferencia_e_config(adm)
    testar_documentos_projudi(adm, pid)
    testar_fila_do_navegador()
    print("Revisão: cancelamento, prazo correndo, lista incompleta, resultado malformado, conferência, configurações, "
          "documentos do Projudi e fila do navegador verificados.")


if __name__ == "__main__":
    main_teste()
