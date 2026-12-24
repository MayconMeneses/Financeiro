from apps.cartoes.models import Compra
from apps.despesas.models import Despesa
from apps.familia.models import Divisao


def divisoes_de(usuario) -> list[Divisao]:
    minhas = Divisao.objects.do_usuario(usuario).select_related("pessoa", "despesa", "compra")
    return list(minhas.prefetch_related("reembolsos"))


def partes_da_conta(conta: Despesa | Compra) -> dict:
    """Total, parte do usuário e parte das outras pessoas."""
    divisoes = list(conta.divisoes.select_related("pessoa").prefetch_related("reembolsos"))
    dos_outros = sum(d.valor for d in divisoes)
    total = conta.valor_total if isinstance(conta, Compra) else conta.realizado + conta.restante
    if any(d.quem_pagou == Divisao.QuemPagou.PESSOA for d in divisoes):
        total += dos_outros  # a despesa gravada já é só a parte do usuário
    return {
        "divisoes": divisoes,
        "total_da_conta": total,
        "dos_outros": dos_outros,
        "minha_parte": max(0, total - dos_outros),
    }
