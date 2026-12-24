"""Datas de vencimento e recorrência."""

from calendar import monthrange
from collections.abc import Iterator
from datetime import date, timedelta
from enum import StrEnum


class Frequencia(StrEnum):
    SEMANAL = "semanal"
    MENSAL = "mensal"
    ANUAL = "anual"
    PERSONALIZADA = "personalizada"


def somar_meses(base: date, meses: int) -> date:
    """Dias 29, 30 e 31 viram o último dia nos meses mais curtos."""
    ano, mes = divmod(base.year * 12 + base.month - 1 + meses, 12)
    return date(ano, mes + 1, min(base.day, monthrange(ano, mes + 1)[1]))


def limites_do_mes(dia: date) -> tuple[date, date]:
    return dia.replace(day=1), dia.replace(day=monthrange(dia.year, dia.month)[1])


def ocorrencias(
    primeira: date, frequencia: str, ate: date, *, depois_de: date | None = None, dias: int = 0
) -> Iterator[date]:
    """Calcula sempre a partir da primeira data, para o dia 31 não se perder em fevereiro."""
    n = 0
    while True:
        match frequencia:
            case Frequencia.SEMANAL:
                data = primeira + timedelta(weeks=n)
            case Frequencia.MENSAL:
                data = somar_meses(primeira, n)
            case Frequencia.ANUAL:
                data = somar_meses(primeira, 12 * n)
            case Frequencia.PERSONALIZADA if dias > 0:
                data = primeira + timedelta(days=dias * n)
            case _:
                raise ValueError("Recorrência inválida.")
        if data > ate:
            return
        if depois_de is None or data > depois_de:
            yield data
        n += 1


FERIADOS = {(1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (11, 20), (12, 25)}


def _pascoa(ano: int) -> date:
    """Algoritmo de Meeus para o calendário gregoriano."""
    a, b, c = ano % 19, ano // 100, ano % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    i = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * i) // 451
    mes, dia = divmod(h + i - 7 * m + 114, 31)
    return date(ano, mes, dia + 1)


def dia_sem_expediente(dia: date) -> str:
    """Só informa: o vencimento não muda. Feriados nacionais, sem os locais."""
    if (dia.month, dia.day) in FERIADOS or dia == _pascoa(dia.year) - timedelta(days=2):
        return "feriado nacional"
    return {5: "sábado", 6: "domingo"}.get(dia.weekday(), "")
