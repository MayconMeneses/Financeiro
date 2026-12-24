from django import forms

from apps.investimentos.models import Investimento
from apps.nucleo.campos import CampoReais, FormFinanceiro
from apps.reservas.models import Cofre


class DestinarForm(FormFinanceiro):
    valor = CampoReais(label="Valor")
    destino = forms.ChoiceField(label="Para onde vai", widget=forms.RadioSelect)

    def __init__(self, *args, usuario, **kwargs):
        super().__init__(*args, usuario=usuario, **kwargs)
        cofres = Cofre.objects.do_usuario(usuario).filter(arquivado_em=None)
        cofres = cofres.exclude(tipo=Cofre.Tipo.DESPESAS)
        separados = Investimento.objects.do_usuario(usuario).filter(encerrado_em=None)
        self.fields["destino"] = forms.ChoiceField(
            label="Para onde vai", widget=forms.RadioSelect,
            choices=[(f"cofre:{c.pk}", f"{c} (continua no saldo, reservado)") for c in cofres]
            + [(f"investimento:{i.pk}", f"{i} (já transferi hoje no banco)") for i in separados]
            + [("despesas", "Despesas futuras (continua no saldo, reservado)"),
               ("livre", "Deixar livre para gastar")],
        )  # fmt: skip
