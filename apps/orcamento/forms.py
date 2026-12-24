from django import forms

from apps.dominio.datas import somar_meses
from apps.nucleo.campos import CampoReais, FormFinanceiro
from apps.nucleo.tempo import hoje


class OrcamentoForm(FormFinanceiro):
    valor = CampoReais(
        label="Quanto pode gastar por mês",
        aceita_zero=True,
        required=False,
        help_text="Deixe vazio para tirar o orçamento desta categoria.",
    )
    mes = forms.TypedChoiceField(label="A partir de", coerce=forms.DateField().to_python)
    so_este_mes = forms.BooleanField(
        label="Só nesse mês", required=False, help_text="Depois volta a valer o orçamento anterior."
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        inicio = hoje().replace(day=1)
        meses = [somar_meses(inicio, n) for n in range(12)]
        self.fields["mes"].choices = [(m.isoformat(), f"{m:%m/%Y}") for m in meses]  # type: ignore[attr-defined]
