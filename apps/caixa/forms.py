from django import forms

from apps.dominio.dinheiro import escrever_reais
from apps.nucleo.campos import CampoData, CampoReais, FormFinanceiro


class ConfiguracaoForm(FormFinanceiro):
    saldo_inicial = CampoReais(
        label="Quanto dinheiro você tem",
        aceita_zero=True,
        aceita_negativo=True,
        help_text="Some contas e dinheiro em mãos. Não inclua limite de cartão nem o que está "
        "em caixinha ou investimento: isso é cadastrado em Dinheiro guardado.",
    )
    data_inicial = CampoData(
        label="Data desse saldo",
        ate_hoje=True,
        help_text="O que você lançar com essa data ou depois altera o saldo. O anterior, não.",
    )
    renda_referencia = CampoReais(
        label="Renda mensal de referência",
        aceita_zero=True,
        help_text="Só uma estimativa. Nunca é tratada como dinheiro disponível.",
    )
    meta_guardar = CampoReais(
        label="Quanto quer guardar por mês, no mínimo",
        aceita_zero=True,
        help_text=f"Uma meta, começando em {escrever_reais(5000)}. Pode ser menor quando faltar.",
    )
    percentual_guardar = forms.IntegerField(
        label="Quanto da sobra planejar para guardar (%)",
        min_value=0,
        max_value=100,
        help_text="O resto da sobra continua livre para gastar.",
    )
