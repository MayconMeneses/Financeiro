from django import template

from apps.dominio.dinheiro import escrever_reais

register = template.Library()

SITUACOES = {
    "pendente": "Pendente", "parcial": "Paga em parte", "paga": "Paga", "atrasada": "Atrasada",
    "cancelada": "Cancelada", "prevista": "Prevista", "recebida": "Recebida",
}  # fmt: skip


FATURAS = {
    "futura": "Futura", "aberta": "Aberta", "fechada": "Fechada, sem valor",
    "pendente": "Fechada, a pagar", "parcial": "Paga em parte", "paga": "Paga",
    "atrasada": "Atrasada",
}  # fmt: skip


@register.filter
def fatura(situacao: str) -> str:
    return FATURAS[situacao]


@register.filter
def reais(centavos: int | None) -> str:
    return "" if centavos is None else escrever_reais(centavos)


@register.filter
def situacao(valor: str, receita: str = "") -> str:
    if receita and valor == "parcial":
        return "Recebida em parte"
    return SITUACOES.get(valor, valor)
