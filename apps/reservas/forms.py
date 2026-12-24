from django import forms

from apps.nucleo.campos import (
    CampoCategoria,
    CampoData,
    CampoDoUsuario,
    CampoReais,
    FormFinanceiro,
)
from apps.reservas.models import Cofre

ETAPAS = [(1, "1 mês"), (3, "3 meses"), (6, "6 meses")]


def _observacoes() -> forms.CharField:
    return forms.CharField(
        label="Observações", max_length=1000, required=False, widget=forms.Textarea({"rows": 3})
    )


class CampoCofre(CampoDoUsuario):
    def __init__(self, **kwargs):
        super().__init__(Cofre.objects.none(), empty_label="Nenhum", required=False, **kwargs)

    def limitar(self, usuario, atual: int | None = None) -> None:
        meus = Cofre.objects.do_usuario(usuario)
        self.queryset = meus.filter(arquivado_em=None) | meus.filter(pk=atual)


class ReservaForm(FormFinanceiro):
    etapa = forms.TypedChoiceField(
        label="Quantos meses de despesas essenciais", choices=ETAPAS, coerce=int, initial=3
    )
    meta = CampoReais(
        label="Meta definida por você",
        required=False,
        help_text="Deixe vazio para calcular pelas suas despesas essenciais.",
    )
    observacoes = _observacoes()


class ObjetivoForm(FormFinanceiro):
    opcionais = ("prioridade", "categoria", "observacoes")

    nome = forms.CharField(label="Objetivo", max_length=60)
    meta = CampoReais(label="Valor desejado")
    prazo = CampoData(
        label="Prazo", required=False, help_text="Serve para calcular quanto guardar por mês."
    )
    prioridade = forms.TypedChoiceField(
        label="Prioridade", choices=Cofre.Prioridade.choices, coerce=int, initial=2
    )
    categoria = CampoCategoria("despesa", label="Categoria", required=False)
    observacoes = _observacoes()


class GuardarForm(FormFinanceiro):
    valor = CampoReais(label="Valor")


class RetirarForm(GuardarForm):
    motivo = forms.CharField(label="Para que você vai usar", max_length=100)
