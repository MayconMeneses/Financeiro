"""Preços e prazos. Tudo o que muda com uma decisão comercial fica aqui."""

from datetime import timedelta

MENSAL, ANUAL = "mensal", "anual"
MESES = {MENSAL: 1, ANUAL: 12}
# Em centavos. O último valor é o atual. Os anteriores seguem na lista enquanto alguém pagar por
# eles: um pagamento de valor desconhecido não libera o uso.
PRECOS = {MENSAL: (2499,), ANUAL: (24990,)}

TESTE = timedelta(days=7)
# Depois do vencimento, o uso continua enquanto a cobrança é tentada de novo.
TOLERANCIA = timedelta(days=7)
# A primeira cobrança pode demorar depois da autorização. Vale uma única vez por conta.
PRIMEIRA_COBRANCA = timedelta(days=3)
# O plano anual não se renova sozinho: o aviso começa antes do fim.
AVISO_ANUAL = timedelta(days=30)
AVISO_TESTE = timedelta(days=2)


def preco(plano: str) -> int:
    return PRECOS[plano][-1]
