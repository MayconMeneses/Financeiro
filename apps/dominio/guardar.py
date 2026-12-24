"""Regra F: quanto planejar para guardar no mês, já contando o que foi guardado.

`guardado` é o líquido do mês que saiu da sobra (guardou menos retirou). Guardar cumpre o
plano: não o reduz e não é descontado de novo do dinheiro livre.
"""


def planejar(plano: int, sobra: int, meta: int, percentual: int, guardado: int = 0) -> int:
    """O plano sobe com a sobra e só cai o necessário para as contas fecharem.

    Gastar a parte livre não o reduz, e retirar de uma reserva antiga não o aumenta.
    """
    alvo = max(meta, (sobra + guardado) * percentual // 100)
    return max(0, min(max(plano, alvo), sobra + max(0, guardado)))


def falta_guardar(plano: int, guardado: int) -> int:
    return max(0, plano - max(0, guardado))
