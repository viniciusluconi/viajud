"""Calendário do escritório em UTC−03:00. O banco conserva instantes UTC para ordenação e expiração."""
import os
import time
from datetime import date, datetime, timedelta, timezone

BRASIL = timezone(timedelta(hours=-3))
ZONA_IANA = "Etc/GMT+3"  # Na família Etc/GMT da IANA, o sinal é invertido.
CAMPOS_INSTANTE = {"criado_em", "atualizado_em", "visto_em", "bloqueado_em", "coletado_em",
                   "_gerado_em", "ultimo_login", "validade", "expira_em", "sessao_confirmada", "retomar_em",
                   "proxima_auto"}


def configurar_processo():
    # Arquivos ZIP e programas auxiliares (p.ex. LibreOffice) também usam o fuso do processo.
    os.environ["TZ"] = ZONA_IANA
    if hasattr(time, "tzset"):
        time.tzset()


def agora():
    return datetime.now(BRASIL)


def hoje():
    return agora().date()


def instante(valor):
    """Datas e horas do SQLite legado estão em UTC. ISO com deslocamento já identifica o instante."""
    if not isinstance(valor, str) or len(valor) <= 10:
        return None
    try:
        d = datetime.fromisoformat(valor.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def iso_local(valor):
    d = instante(valor)
    return d.astimezone(BRASIL).isoformat() if d else valor


def formatar(valor, formato="%d/%m/%Y às %H:%M:%S (UTC−03:00)"):
    d = instante(valor)
    if isinstance(valor, str) and len(valor) == 10:
        try:
            return date.fromisoformat(valor).strftime("%d/%m/%Y")
        except ValueError:
            pass
    return d.astimezone(BRASIL).strftime(formato) if d else valor or ""


def horarios_da_resposta(dados):
    if isinstance(dados, dict):
        return {k: iso_local(v) if k in CAMPOS_INSTANTE else horarios_da_resposta(v) for k, v in dados.items()}
    if isinstance(dados, list):
        return [horarios_da_resposta(item) for item in dados]
    return dados
