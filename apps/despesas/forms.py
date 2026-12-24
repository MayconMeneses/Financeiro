from django import forms

from apps.caixa.models import FormaPagamento
from apps.nucleo.campos import CampoCategoria, CampoData, CampoReais, FormFinanceiro
from apps.nucleo.tempo import hoje
from apps.recorrencias.models import Responsabilidade, TipoDespesa


class DespesaForm(FormFinanceiro):
    opcionais = ("tipo", "responsabilidade", "observacoes")

    descricao = forms.CharField(
        label="Descrição",
        max_length=120,
        widget=forms.TextInput(attrs={"list": "descricoes", "autocomplete": "off"}),
    )
    previsto = CampoReais(label="Valor")
    categoria = CampoCategoria("despesa", label="Categoria")
    vencimento = CampoData(label="Vencimento")
    forma = forms.ChoiceField(label="Forma de pagamento", choices=FormaPagamento.choices)
    paga = forms.BooleanField(
        label="Já está paga",
        required=False,
        help_text="O pagamento fica na data do vencimento. Se pagou em outro dia, "
        "deixe desmarcado e registre o pagamento depois.",
    )
    tipo = forms.ChoiceField(label="Tipo", choices=TipoDespesa.choices, initial="variavel")
    responsabilidade = forms.ChoiceField(
        label="Responsabilidade", choices=Responsabilidade.choices, initial="pessoal"
    )
    observacoes = forms.CharField(
        label="Observações", max_length=1000, required=False, widget=forms.Textarea({"rows": 3})
    )

    def __init__(self, *args, editando=False, **kwargs):
        super().__init__(*args, **kwargs)
        if editando:
            del self.fields["paga"]
            self.fields["previsto"].label = "Valor previsto"

    def clean(self):
        dados = super().clean()
        data = dados.get("vencimento")
        if dados.get("paga") and data and data > hoje():
            self.add_error(
                "vencimento",
                "Para uma conta paga antes de vencer, cadastre e depois registre o pagamento.",
            )
        return dados


class PagarForm(FormFinanceiro):
    valor = CampoReais(label="Valor pago")
    data = CampoData(label="Data do pagamento", ate_hoje=True)  # type: ignore[assignment]
    forma = forms.ChoiceField(label="Forma de pagamento", choices=FormaPagamento.choices)
    quitar = forms.TypedChoiceField(
        label="Se pagou menos que o previsto",
        required=False,
        coerce=lambda v: v == "sim",
        empty_value=False,  # type: ignore[arg-type]
        choices=[
            ("nao", "Ainda falta pagar o restante"),
            ("sim", "A conta foi quitada por este valor"),
        ],
        widget=forms.RadioSelect,
    )

    def __init__(self, *args, restante: int, **kwargs):
        super().__init__(*args, **kwargs)
        self.restante = restante

    def clean(self):
        dados = super().clean()
        self.exigir_escolha("quitar", self.restante)
        return dados
