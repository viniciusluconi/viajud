"""Atualização automática das listas de intimações (Projudi e o eproc de cada tribunal com acesso cadastrado).

Quando a lista é relida no tribunal:
- de tempos em tempos: a cada `lista_auto_min` minutos (padrão 30; 0 desliga), dentro do horário escolhido em
  Configurações › Tribunais (`lista_auto_inicio` a `lista_auto_fim`; horários iguais valem para o dia todo);
- quando a tela pede: o app aberto ou recarregado, a aba de volta ao primeiro plano, a página fechada. Se a lista
  acabou de ser lida (menos de um minuto), não é relida;
- depois de uma falha passageira (tribunal fora do ar, rede), com esperas crescentes: 2, 5, 10 e 20 minutos;
- nunca com o login suspenso por recusa (senha, código, CAPTCHA): repetir sozinho bloquearia a conta;
- nunca no meio de outro trabalho do navegador (autos, protocolo, a tela do tribunal na mão de alguém): espera ele
  terminar e lê em seguida.
"""
import threading
import time
import traceback
from datetime import datetime, timedelta

from . import db, horario, pipeline, sistemas
from .config import SISTEMAS

PADRAO_MIN = 30
INICIO_PADRAO, FIM_PADRAO = "06:00", "22:00"
VERIFICAR_S = 30                     # o agendador confere as listas a cada 30 segundos
RECENTE_S = 60                       # pedido da tela: lista lida há menos de um minuto não é relida
ESPERAS_FALHA_MIN = (2, 5, 10, 20)   # depois de 1, 2, 3 e 4 ou mais falhas seguidas (nunca acima do intervalo)
ESPERA_TELA_MAX_S = 120              # pedido da tela depois de uma falha: no máximo 2 minutos de espera
_INICIADO = False
_TRAVA = threading.Lock()


def intervalo_min():
    """Minutos entre as atualizações automáticas (0: desligadas)."""
    return db.cfg_int("lista_auto_min", PADRAO_MIN, 0, 240)


def _minutos(hhmm):
    h, m = str(hhmm).strip().split(":")
    h, m = int(h), int(m)
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError(hhmm)
    return h * 60 + m


def validar_horario(texto):
    """'HH:MM' normalizado, ou ValueError."""
    m = _minutos(texto)
    return f"{m // 60:02d}:{m % 60:02d}"


def janela():
    """(início, fim) em minutos do dia, ou None quando vale o dia todo."""
    try:
        a = _minutos(db.cfg_ler("lista_auto_inicio", INICIO_PADRAO) or INICIO_PADRAO)
        b = _minutos(db.cfg_ler("lista_auto_fim", FIM_PADRAO) or FIM_PADRAO)
    except (ValueError, TypeError):
        return None
    return None if a == b else (a, b)


def dentro_da_janela(quando=None):
    j = janela()
    if j is None:
        return True
    d = quando or horario.agora()
    m = d.hour * 60 + d.minute
    a, b = j
    return a <= m < b if a < b else (m >= a or m < b)        # janela que atravessa a meia-noite


def _ajustar_a_janela(epoch):
    """O primeiro instante a partir de `epoch` dentro do horário das atualizações automáticas."""
    j = janela()
    d = datetime.fromtimestamp(epoch, horario.BRASIL)
    if j is None or dentro_da_janela(d):
        return epoch
    inicio = d.replace(hour=j[0] // 60, minute=j[0] % 60, second=0, microsecond=0)
    if inicio <= d:
        inicio += timedelta(days=1)
    return inicio.timestamp()


def espera_apos_falha(falhas):
    """Segundos até a próxima tentativa depois de `falhas` falhas seguidas."""
    if falhas <= 0:
        return 0
    minutos = ESPERAS_FALHA_MIN[min(falhas, len(ESPERAS_FALHA_MIN)) - 1]
    return min(minutos, intervalo_min() or PADRAO_MIN) * 60


def ultima_leitura(sistema):
    """Instante (epoch) da última lista lida com sucesso: a desta execução do servidor ou, antes dela, a do banco."""
    r = pipeline.LISTA_RESULTADO[sistema]
    if r["ok"]:
        return r["fim"]
    lista = db.um("SELECT atualizado_em FROM listas WHERE sistema=?", (sistema,))
    d = horario.instante(lista["atualizado_em"]) if lista else None
    return d.timestamp() if d else 0.0


def proxima(sistema):
    """Quando a próxima atualização automática vence (epoch, sem considerar o horário), ou None se não há (desligada,
    acesso não cadastrado ou login suspenso por recusa)."""
    intervalo = intervalo_min()
    if not intervalo or not sistemas.configurado(sistema) or sistemas.suspensao(sistema):
        return None
    r = pipeline.LISTA_RESULTADO[sistema]
    if r["ok"] is False:
        return r["fim"] + espera_apos_falha(r["falhas"])
    return ultima_leitura(sistema) + intervalo * 60


def verificar(agora=None):
    """Uma volta do agendador: inicia as atualizações vencidas. Devolve os sistemas iniciados."""
    agora = agora or time.time()
    if not dentro_da_janela(datetime.fromtimestamp(agora, horario.BRASIL)):
        return []
    iniciados = []
    for s in SISTEMAS:
        p = proxima(s)
        if p is None or agora < p or pipeline.ATUALIZANDO[s] or pipeline.FILA_COLETA[s].qsize() or sistemas.ocupado(s):
            continue
        if pipeline.atualizar_lista(s):
            iniciados.append(s)
    return iniciados


def pedir(sistema):
    """Atualização pedida pela tela (abrir, voltar, recarregar ou fechar a página). Devolve "iniciada" ou o motivo de
    não ter iniciado."""
    if not sistemas.configurado(sistema):
        return "sem_cadastro"
    if pipeline.ATUALIZANDO[sistema]:
        return "atualizando"
    if sistemas.suspensao(sistema):
        return "login_suspenso"
    agora = time.time()
    if agora - ultima_leitura(sistema) < RECENTE_S:
        return "recente"
    r = pipeline.LISTA_RESULTADO[sistema]
    if r["ok"] is False and agora - r["fim"] < min(espera_apos_falha(r["falhas"]), ESPERA_TELA_MAX_S):
        return "aguardando"
    if pipeline.FILA_COLETA[sistema].qsize() or sistemas.ocupado(sistema):
        return "ocupado"                 # o agendador lê assim que o navegador terminar
    return "iniciada" if pipeline.atualizar_lista(sistema) else "atualizando"


def _instante(epoch):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(epoch)) if epoch else None


def estado(sistema):
    """Para a tela: intervalo, horário e quando vem a próxima atualização automática."""
    intervalo = intervalo_min()
    j = janela()
    p = proxima(sistema)
    if p is not None:
        p = _ajustar_a_janela(max(p, time.time()))
    motivo = ""
    if not intervalo:
        motivo = "desligada"
    elif not sistemas.configurado(sistema):
        motivo = "sem_cadastro"
    elif sistemas.suspensao(sistema):
        motivo = "login_suspenso"
    return {"intervalo": intervalo, "janela": "" if j is None else f"{j[0] // 60:02d}:{j[0] % 60:02d}–{j[1] // 60:02d}:"
            f"{j[1] % 60:02d}", "proxima_auto": _instante(p), "motivo": motivo,
            "falhas": pipeline.LISTA_RESULTADO[sistema]["falhas"]}


def _laco():
    time.sleep(20)                       # deixa o servidor terminar de subir
    while True:
        try:
            verificar()
        except Exception:  # noqa: BLE001 - o agendador não pode parar
            traceback.print_exc()
        time.sleep(VERIFICAR_S)


def iniciar():
    global _INICIADO
    with _TRAVA:
        if _INICIADO:
            return
        _INICIADO = True
    threading.Thread(target=_laco, daemon=True, name="agenda-listas").start()
