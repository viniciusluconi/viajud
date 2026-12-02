"""Atualização das listas só a pedido, um tribunal de cada vez (/api/fila/atualizar), e a mesa sem lista "todas".

Sem navegador nem tribunal: a leitura da lista é trocada por um registro de chamadas.
Uso: bash testes/rodar.sh test_atualizacao_manual
"""
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
H = {"X-VIAJUD": "1"}
FALHAS = []


def confere(nome, obtido, esperado):
    if obtido == esperado:
        print(f"ok    {nome}")
    else:
        FALHAS.append(nome)
        print(f"FALHA {nome}: esperado {esperado!r}, obtido {obtido!r}")


def main_teste():
    with TemporaryDirectory() as dados:
        os.environ["VIAJUD_DADOS"] = dados
        from app import cripto, db, main, pipeline
        from app.config import ORIGENS_2G
        db.iniciar()
        chamadas = []
        pipeline.atualizar_lista = lambda s: chamadas.append(s) or True
        for s in ("projudi", "eproc", "eproc_tjsc", *ORIGENS_2G):
            cripto.segredo_gravar(f"{s}_usuario", "123")
            cripto.segredo_gravar(f"{s}_senha", "x")

        confere("sem agendador das listas", (RAIZ / "app" / "agenda.py").exists(), False)
        confere("o servidor não inicia leitura sozinho", hasattr(main, "agenda"), False)
        c = TestClient(main.app)
        c.post("/api/setup", json=dict(login="admin", nome="Teste", senha="123456"), headers=H).raise_for_status()

        # Pedido automático (versões antigas do app): ignorado, nada é lido no tribunal.
        r = c.post("/api/fila/atualizar", json={"automatico": True}, headers=H)
        confere("automático: ignorado", (r.status_code, r.json()["iniciados"], chamadas), (200, [], []))

        # Sem tribunal escolhido: não atualiza todos.
        for corpo in ({}, {"sistemas": []}, {"sistemas": None}, {"sistemas": ["xyz"]}, {"sistemas": "projudi"}):
            r = c.post("/api/fila/atualizar", json=corpo, headers=H)
            confere(f"sem tribunal {corpo}: recusado", r.status_code, 400)
        confere("sem tribunal: nada lido", chamadas, [])

        # Dois tribunais no mesmo pedido: recusado (um de cada vez).
        r = c.post("/api/fila/atualizar", json={"sistemas": ["projudi", "eproc"]}, headers=H)
        confere("dois tribunais: recusado", (r.status_code, chamadas), (400, []))

        # Um tribunal: só ele (com as origens de 2º grau da mesma lista).
        r = c.post("/api/fila/atualizar", json={"sistemas": ["projudi"]}, headers=H)
        confere("Projudi: só ele", (r.status_code, r.json()["iniciados"], chamadas), (200, ["projudi"], ["projudi"]))
        chamadas.clear()
        mesa = ["eproc", *(o for o, g in ORIGENS_2G.items() if g == "eproc")]
        r = c.post("/api/fila/atualizar", json={"sistemas": mesa}, headers=H)
        confere("eproc do TJPR: a mesa dele", (r.status_code, chamadas), (200, mesa))
        chamadas.clear()

        # A mesa mostra um tribunal por vez: não há lista "todas", e o estado das listas não traz agenda.
        confere("lista todas: recusada", c.get("/api/fila?sistema=todas", headers=H).status_code, 400)
        r = c.get("/api/fila?sistema=projudi", headers=H)
        confere("lista do Projudi", r.status_code, 200)
        confere("sem atualização automática no estado", "auto" in r.json()["listas"]["projudi"], False)
        confere("abrir a lista não lê no tribunal", chamadas, [])

    if FALHAS:
        print(f"\n{len(FALHAS)} falha(s)")
        sys.exit(1)
    print("\nTudo certo.")


if __name__ == "__main__":
    main_teste()
