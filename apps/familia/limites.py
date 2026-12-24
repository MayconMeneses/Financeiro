"""Limites que despesas e compras respeitam quando são divididas. Não importa modelos."""

from apps.caixa.servicos import OperacaoInvalida


def exigir_divisao_ate(conta, total: int) -> None:
    dos_outros = sum(d.valor for d in conta.divisoes.filter(quem_pagou="eu"))
    if dos_outros > total:
        raise OperacaoInvalida("A parte das outras pessoas passa desse valor. Reveja a divisão.")


def exigir_sem_reembolso(conta) -> None:
    if conta.divisoes.filter(reembolsos__estornado=False).exists():
        raise OperacaoInvalida("Já houve reembolso desta conta. Estorne o reembolso antes.")
