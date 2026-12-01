"""Atualização automática das listas (app/agenda.py) e o pedido da tela (/api/fila/atualizar com "automatico").

Sem navegador nem tribunal: a leitura da lista é trocada por um registro de chamadas.
Uso: python3 testes/test_agenda.py
"""
import json
import os
import sys
import time
from datetime import datetime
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
        from app import agenda, cripto, db, horario, main, pipeline, sistemas
        db.iniciar()
        for k, v in main.PADROES.items():
            db.cfg_gravar(k, v)
        chamadas = []

        def atualizar_falso(s):
            chamadas.append(s)
            return True

        pipeline.atualizar_lista = atualizar_falso
        cripto.segredo_gravar("projudi_usuario", "123")
        cripto.segredo_gravar("projudi_senha", "x")
        r = pipeline.LISTA_RESULTADO["projudi"]
        # 14:00 de uma segunda-feira no horário do escritório (UTC−03:00)
        meio_dia = datetime(2026, 11, 30, 14, 0, tzinfo=horario.BRASIL).timestamp()

        def rodada(instante):
            chamadas.clear()
            agenda.verificar(instante)
            return list(chamadas)

        confere("sem leitura nenhuma: atualiza já", rodada(meio_dia), ["projudi"])
        confere("só os sistemas com acesso cadastrado", sistemas.configurado("eproc"), False)
        r.update(fim=meio_dia - 10 * 60, ok=True, falhas=0)
        confere("lida há 10 min (intervalo 30): espera", rodada(meio_dia), [])
        confere("lida há 31 min: atualiza", rodada(meio_dia + 21 * 60), ["projudi"])
        db.cfg_gravar("lista_auto_min", "60")
        confere("intervalo de 60 min: lida há 31 min espera", rodada(meio_dia + 21 * 60), [])
        db.cfg_gravar("lista_auto_min", "30")

        r.update(fim=meio_dia - 60, ok=False, falhas=1)
        confere("1 falha há 1 min (espera 2 min): espera", rodada(meio_dia), [])
        confere("1 falha há 3 min: tenta de novo", rodada(meio_dia + 120), ["projudi"])
        esperas = [agenda.espera_apos_falha(n) // 60 for n in (1, 2, 3, 4, 7)]
        confere("esperas crescentes depois de falhas (min)", esperas, [2, 5, 10, 20, 20])
        db.cfg_gravar("lista_auto_min", "15")
        confere("espera nunca acima do intervalo", agenda.espera_apos_falha(4) // 60, 15)
        db.cfg_gravar("lista_auto_min", "30")

        r.update(fim=0.0, ok=None, falhas=0)
        noite = datetime(2026, 11, 30, 23, 30, tzinfo=horario.BRASIL).timestamp()
        confere("fora do horário (06:00–22:00): não atualiza", rodada(noite), [])
        db.cfg_gravar_varios({"lista_auto_inicio": "22:00", "lista_auto_fim": "06:00"})
        confere("horário que atravessa a meia-noite", rodada(noite), ["projudi"])
        db.cfg_gravar_varios({"lista_auto_inicio": "08:00", "lista_auto_fim": "08:00"})
        confere("horários iguais: o dia todo", rodada(noite), ["projudi"])
        db.cfg_gravar_varios({"lista_auto_inicio": "06:00", "lista_auto_fim": "22:00"})
        db.cfg_gravar("lista_auto_min", "0")
        confere("intervalo 0: desligada", rodada(meio_dia), [])
        confere("estado: desligada", agenda.estado("projudi")["motivo"], "desligada")
        db.cfg_gravar("lista_auto_min", "30")

        pipeline.ATUALIZANDO["projudi"] = True
        confere("já atualizando: não repete", rodada(meio_dia), [])
        pipeline.ATUALIZANDO["projudi"] = False
        pipeline.FILA_COLETA["projudi"].put({"id": 1})
        confere("navegador com autos na fila: espera", rodada(meio_dia), [])
        pipeline.FILA_COLETA["projudi"].get()

        # login suspenso por recusa: nem a agenda nem a tela tentam
        db.cfg_gravar("projudi_login_suspenso", json.dumps({"tipo": "credenciais", "mensagem": "Senha recusada.",
                                                            "desde": time.time(), "ate": None}))
        confere("login suspenso: a agenda não tenta", rodada(meio_dia), [])
        confere("login suspenso: a tela não tenta", agenda.pedir("projudi"), "login_suspenso")
        confere("estado: login suspenso", agenda.estado("projudi")["motivo"], "login_suspenso")
        db.cfg_gravar("projudi_login_suspenso", json.dumps({"tipo": "inconclusivo", "mensagem": "Página estranha.",
                                                            "desde": time.time() - 900, "ate": time.time() - 1}))
        confere("pausa vencida: volta a valer", sistemas.suspensao("projudi"), None)
        sistemas.credenciais_alteradas("projudi")

        # pedido da tela (abrir, voltar, recarregar, fechar a página)
        r.update(fim=time.time() - 20, ok=True, falhas=0)
        chamadas.clear()
        confere("pedido da tela: lida há 20 s não relê", agenda.pedir("projudi"), "recente")
        r.update(fim=time.time() - 30, ok=False, falhas=3)
        confere("pedido da tela: falha há 30 s espera", agenda.pedir("projudi"), "aguardando")
        r.update(fim=time.time() - 150, ok=False, falhas=3)
        confere("pedido da tela: falha há 2,5 min tenta (no máximo 2 min de espera)", agenda.pedir("projudi"), "iniciada")
        r.update(fim=time.time() - 300, ok=True, falhas=0)
        confere("pedido da tela: lida há 5 min relê", agenda.pedir("projudi"), "iniciada")
        confere("pedido da tela: sem acesso cadastrado", agenda.pedir("eproc"), "sem_cadastro")

        # depois de um reinício do servidor, a última leitura vem do banco
        r.update(fim=0.0, ok=None, falhas=0)
        db.executar("INSERT INTO listas(sistema, atualizado_em, mensagem, avisos) VALUES('projudi', ?, '1 processo(s)', '[]')",
                    (time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(time.time() - 10)),))
        confere("lista do banco lida há 10 s: a tela não relê", agenda.pedir("projudi"), "recente")
        est = agenda.estado("projudi")
        proxima = horario.instante(est["proxima_auto"]).timestamp() if est["proxima_auto"] else 0
        esperado = agenda._ajustar_a_janela(time.time() - 10 + 30 * 60)
        confere("estado: próxima automática 30 min depois da última leitura (dentro do horário)",
                abs(proxima - esperado) < 3, True)
        confere("estado: horário", est["janela"], "06:00–22:00")

        # API: o pedido automático e a validação das opções
        c = TestClient(main.app)
        c.post("/api/setup", json=dict(login="admin", nome="Teste", senha="123456"), headers=H).raise_for_status()
        db.executar("DELETE FROM listas")
        r.update(fim=time.time() - 3600, ok=True, falhas=0)
        chamadas.clear()
        resp = c.post("/api/fila/atualizar", json={"automatico": True}, headers=H).json()
        confere("API automática: inicia o que está vencido", (resp["iniciados"], chamadas), (["projudi"], ["projudi"]))
        r.update(fim=time.time(), ok=True, falhas=0)
        resp = c.post("/api/fila/atualizar", json={"automatico": True}, headers=H).json()
        confere("API automática: não relê o que acabou de ler", resp["motivos"], {"projudi": "recente"})
        fila = c.get("/api/fila?sistema=projudi").json()
        confere("API: estado da atualização automática na fila", fila["listas"]["projudi"]["auto"]["intervalo"], 30)
        for valor, codigo in (("5", 400), ("0", 200), ("45", 200), ("300", 400), ("abc", 400)):
            confere(f"config: intervalo {valor}", c.post("/api/config", json={"lista_auto_min": valor}, headers=H).status_code,
                    codigo)
        confere("config: horário inválido", c.post("/api/config", json={"lista_auto_inicio": "25:00"}, headers=H).status_code,
                400)
        confere("config: horário normalizado", (c.post("/api/config", json={"lista_auto_fim": "7:5"}, headers=H).status_code,
                                                db.cfg_ler("lista_auto_fim")), (200, "07:05"))
    if FALHAS:
        print(f"agenda: {len(FALHAS)} falha(s)")
        sys.exit(1)
    print("agenda: todos os testes passaram")


if __name__ == "__main__":
    main_teste()
