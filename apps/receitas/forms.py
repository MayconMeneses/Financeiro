from django import forms

from apps.caixa.models import FormaPagamento
from apps.nucleo.campos import CampoCategoria, CampoData, CampoReais, FormFinanceiro
from apps.nucleo.tempo import hoje


class ReceitaForm(FormFinanceiro):
    opcionais = ("origem", "extraordinaria", "observacoes")

    descricao = forms.CharField(label="Descrição", max_length=120)
    previsto = CampoReais(label="Valor")
    data_prevista = CampoData(label="Data")
    categoria = CampoCategoria("receita", label="Categoria")
    recebida = forms.BooleanField(
        label="Já recebi este valor",
        required=False,
        help_text="Sem marcar, fica como previsão e não aumenta o saldo.",
    )
    origem = forms.CharField(label="De quem ou de onde", max_length=80, required=False)
    extraordinaria = forms.BooleanField(
        label="É uma receita extraordinária",
        required=False,
        help_text="Fica fora da estimativa de renda.",
    )
    observacoes = forms.CharField(
        label="Observações", max_length=1000, required=False, widget=forms.Textarea({"rows": 3})
    )

    def __init__(self, *args, editando=False, **kwargs):
        super().__init__(*args, **kwargs)
        if editando:
            del self.fields["recebida"]
            self.fields["previsto"].label = "Valor previsto"
            self.fields["data_prevista"].label = "Data prevista"

    def clean(self):
        dados = super().clean()
        data = dados.get("data_prevista")
        if dados.get("recebida") and data and data > hoje():
            self.add_error("data_prevista", "Se já recebeu, a data não pode estar no futuro.")
        return dados


class ReceberForm(FormFinanceiro):
    valor = CampoReais(label="Valor recebido")
    data = CampoData(label="Data do recebimento", ate_hoje=True)  # type: ignore[assignment]
    forma = forms.ChoiceField(label="Como recebeu", choices=FormaPagamento.choices)
    encerrar = forms.TypedChoiceField(
        label="Se recebeu menos que o previsto",
        required=False,
        coerce=lambda v: v == "sim",
        empty_value=False,  # type: ignore[arg-type]
        choices=[("nao", "Ainda falta receber o restante"), ("sim", "Não vou receber o restante")],
        widget=forms.RadioSelect,
    )

    def __init__(self, *args, restante: int, **kwargs):
        super().__init__(*args, **kwargs)
        self.restante = restante

    def clean(self):
        dados = super().clean()
        self.exigir_escolha("encerrar", self.restante)
        return dados
