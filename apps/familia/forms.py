from django import forms

from apps.caixa.models import FormaPagamento
from apps.familia.models import Pessoa
from apps.nucleo.campos import (
    CampoCategoria,
    CampoData,
    CampoDoUsuario,
    CampoReais,
    FormFinanceiro,
)


class CampoPessoa(CampoDoUsuario):
    def __init__(self, **kwargs):
        super().__init__(Pessoa.objects.none(), empty_label="Escolha", **kwargs)

    def limitar(self, usuario, atual: int | None = None) -> None:
        minhas = Pessoa.objects.do_usuario(usuario)
        self.queryset = minhas.filter(arquivada=False) | minhas.filter(pk=atual)


class PessoaForm(FormFinanceiro):
    nome = forms.CharField(
        label="Nome ou apelido", max_length=60, help_text="A pessoa não terá acesso ao sistema."
    )
    arquivada = forms.BooleanField(
        label="Arquivar", required=False, help_text="Some das novas divisões. O histórico continua."
    )

    def __init__(self, *args, editando=False, **kwargs):
        super().__init__(*args, **kwargs)
        if not editando:
            del self.fields["arquivada"]


class DividirForm(FormFinanceiro):
    pessoa = CampoPessoa(label="Pessoa")
    valor = CampoReais(label="Parte dessa pessoa")


class ReembolsoForm(FormFinanceiro):
    valor = CampoReais(label="Valor recebido")
    data = CampoData(label="Data", ate_hoje=True)  # type: ignore[assignment]
    forma = forms.ChoiceField(label="Como recebeu", choices=FormaPagamento.choices)


class PagaPorForm(FormFinanceiro):
    opcionais = ("forma", "observacoes")

    descricao = forms.CharField(label="Descrição", max_length=120)
    pessoa = CampoPessoa(label="Quem pagou")
    total = CampoReais(label="Valor total da conta")
    previsto = CampoReais(label="A sua parte")
    categoria = CampoCategoria("despesa", label="Categoria")
    vencimento = CampoData(label="Acertar até")
    forma = forms.ChoiceField(label="Forma prevista", choices=FormaPagamento.choices, initial="pix")
    observacoes = forms.CharField(
        label="Observações", max_length=1000, required=False, widget=forms.Textarea({"rows": 3})
    )
