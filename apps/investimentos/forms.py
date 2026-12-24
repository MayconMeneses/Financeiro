from django import forms

from apps.caixa.models import FormaPagamento
from apps.investimentos.models import EventoInvestimento, Investimento
from apps.nucleo.campos import CampoData, CampoReais, FormFinanceiro
from apps.nucleo.tempo import hoje
from apps.reservas.forms import CampoCofre

Tipo = EventoInvestimento.Tipo
ROTULOS = {
    Tipo.APLICACAO: "Valor aplicado",
    Tipo.RESGATE: "Valor resgatado",
    Tipo.RENDIMENTO: "Rendimento informado pelo banco",
    Tipo.ATUALIZACAO: "Saldo que o banco mostra agora",
}


class ComCiente(FormFinanceiro):
    """A caixa de confirmação só aparece quando o valor passa da sobra."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.data.get("ciente"):
            self.pedir_ciente()

    def pedir_ciente(self) -> None:
        self.fields["ciente"] = forms.BooleanField(
            label="Já fiz essa transferência no banco e quero registrar assim mesmo",
            required=False,
        )


class InvestimentoForm(ComCiente):
    opcionais: tuple[str, ...] = ("observacoes",)

    nome = forms.CharField(label="Nome", max_length=60)
    tipo = forms.ChoiceField(label="Tipo", choices=Investimento.Tipo.choices)
    instituicao = forms.CharField(label="Instituição", max_length=60, required=False)
    liquidez = forms.ChoiceField(
        label="Quando dá para resgatar", choices=Investimento.Liquidez.choices, required=False,
        help_text="Sem essa informação, o valor não aparece como disponível para resgate.",
    )  # fmt: skip
    cofre = CampoCofre(label="Faz parte de qual reserva ou objetivo")
    observacoes = forms.CharField(
        label="Observações", max_length=1000, required=False, widget=forms.Textarea({"rows": 3})
    )


class NovoInvestimentoForm(InvestimentoForm):
    ja_existia = forms.ChoiceField(
        label="Esse dinheiro ainda está no saldo do sistema?",
        choices=[
            ("nao", "Sim. Saiu do saldo agora, e ele deve diminuir"),
            ("sim", "Não. Já estava separado, e o saldo não muda"),
        ],
        widget=forms.RadioSelect,
    )
    valor = CampoReais(label="Valor")
    data = CampoData(label="Data", ate_hoje=True, initial=hoje)  # type: ignore[assignment]
    forma = forms.ChoiceField(
        label="Forma", choices=FormaPagamento.choices, initial="transferencia"
    )
    do_reservado = forms.BooleanField(
        label="Usar o que já reservei no saldo para essa reserva ou objetivo", required=False,
        help_text="Evita descontar o mesmo valor duas vezes.", initial=True,
    )  # fmt: skip


class EventoForm(ComCiente):
    valor = CampoReais(label="Valor")
    data = CampoData(label="Data", ate_hoje=True, initial=hoje)  # type: ignore[assignment]
    forma = forms.ChoiceField(
        label="Forma", choices=FormaPagamento.choices, initial="transferencia"
    )
    motivo = forms.CharField(label="Para que você vai usar", max_length=100)
    reservado = forms.BooleanField(required=False)

    def __init__(self, *args, tipo: str, investimento: Investimento, reservado: int, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["valor"].label = ROTULOS[Tipo(tipo)]
        if tipo == Tipo.ATUALIZACAO:
            self.fields["valor"] = CampoReais(label=ROTULOS[Tipo.ATUALIZACAO], aceita_zero=True)
        if tipo not in (Tipo.APLICACAO, Tipo.RESGATE):
            del self.fields["forma"]
        if tipo != Tipo.RESGATE:
            del self.fields["motivo"]
        if tipo == Tipo.APLICACAO and reservado:
            self.fields["reservado"].label = f"Usar o que já reservei para {investimento.cofre}"
            self.fields["reservado"].initial = True
        elif tipo == Tipo.RESGATE and investimento.cofre:
            self.fields["reservado"].label = f"Manter reservado para {investimento.cofre}"
        else:
            del self.fields["reservado"]
