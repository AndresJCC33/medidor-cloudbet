"""Fechas: todo se guarda en hora de Caracas (UTC−4, sin horario de verano)."""
from datetime import datetime, timedelta, timezone

CARACAS = timezone(timedelta(hours=-4))


def ahora():
    return datetime.now(CARACAS)


def leer(s):
    """Texto ISO (con zona, con «Z» o sin nada = Caracas) → datetime en hora de Caracas; None si no se entiende."""
    if isinstance(s, datetime):
        return s.astimezone(CARACAS) if s.tzinfo else s.replace(tzinfo=CARACAS)
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return d.astimezone(CARACAS) if d.tzinfo else d.replace(tzinfo=CARACAS)


def iso(d):
    return d.astimezone(CARACAS).isoformat(timespec="seconds")


def dia(d):
    return d.astimezone(CARACAS).strftime("%Y-%m-%d")


def minutos(a, b):
    """Minutos de a hasta b."""
    return (b - a).total_seconds() / 60
