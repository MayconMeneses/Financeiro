from django import forms

from apps.alertas.consultas import Tipo
from apps.nucleo.campos import FormFinanceiro

ANTECEDENCIAS = [
    (7, "7 dias antes, e segue até o dia"),
    (3, "3 dias antes, e segue até o dia"),
    (1, "1 dia antes e no dia"),
    (0, "Só no dia"),
]


class AlertasForm(FormFinanceiro):
    antecedencia = forms.TypedChoiceField(
        label="Avisar sobre vencimentos", choices=ANTECEDENCIAS, coerce=int
    )
    percentual_orcamento = forms.IntegerField(
        label="Avisar quando o orçamento chegar a (%)", min_value=1, max_value=100
    )
    percentual_renda = forms.IntegerField(
        label="Compra parcelada é elevada a partir de (% da renda)",
        min_value=1,
        max_value=100,
        help_text="Calculado sobre a renda mensal de referência.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for tipo in Tipo:
            self.fields[tipo.value] = forms.BooleanField(label=tipo.label, required=False)

    @property
    def desligados(self) -> list[str]:
        return [tipo.value for tipo in Tipo if not self.cleaned_data[tipo.value]]
