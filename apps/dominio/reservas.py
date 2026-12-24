"""Metas de reserva e objetivos. Só contas, sem presumir rendimento."""

from collections.abc import Sequence
from datetime import date

from apps.dominio.datas import somar_meses

ETAPAS = (1, 3, 6)
MESES_MINIMOS = 3
MESES_MAXIMOS = 6


def _para_cima(valor: int, partes: int) -> int:
    return -(-valor // partes)


def media_essencial(totais: Sequence[int]) -> int | None:
    """Média dos últimos meses completos. None quando o histórico ainda é curto."""
    recentes = list(totais)[-MESES_MAXIMOS:]
    if len(recentes) < MESES_MINIMOS:
        return None
    return _para_cima(sum(recentes), len(recentes))


def percentual(guardado: int, meta: int) -> int:
    return min(100, guardado * 100 // meta) if meta else 0


def meses_ate(hoje: date, prazo: date) -> int:
    """Conta o mês atual e o do prazo. Prazo vencido vale um mês: falta tudo agora."""
    return max(1, (prazo.year - hoje.year) * 12 + prazo.month - hoje.month + 1)


def por_mes(restante: int, hoje: date, prazo: date | None) -> int | None:
    return None if prazo is None else _para_cima(restante, meses_ate(hoje, prazo))


def conclusao(restante: int, ritmo: int, hoje: date) -> date | None:
    """Mês previsto, mantendo o ritmo real de depósitos. None quando não há ritmo."""
    if ritmo <= 0 or restante <= 0:
        return None
    return somar_meses(hoje.replace(day=1), _para_cima(restante, ritmo))


def distribuir(
    valor: int, reserva: int | None, falta_um_mes: int, falta_reserva: int,
    objetivos: Sequence[tuple[int, int, int]],
) -> list[tuple[int, int]]:  # fmt: skip
    """Reserva até um mês; objetivos na ordem, pelo mês; reserva até a meta; resto dos objetivos.

    `objetivos` traz (id, falta no mês, falta no total). Devolve (id, valor).
    """
    pedidos: list[tuple[int, int]] = []
    if reserva is not None:
        pedidos.append((reserva, min(falta_um_mes, falta_reserva)))
    pedidos += [(pk, no_mes) for pk, no_mes, _ in objetivos]
    if reserva is not None:
        pedidos.append((reserva, falta_reserva - min(falta_um_mes, falta_reserva)))
    pedidos += [(pk, total - no_mes) for pk, no_mes, total in objetivos]
    partes: dict[int, int] = {}
    for pk, pedido in pedidos:
        parte = min(valor, max(0, pedido))
        if parte:
            partes[pk] = partes.get(pk, 0) + parte
            valor -= parte
    return list(partes.items())
