import re

from django import forms
from django.core.exceptions import ValidationError
from django.utils.formats import date_format

from apps.caixa.models import FormaPagamento
from apps.cartoes.models import Ajuste, Cartao
from apps.dominio.datas import somar_meses
from apps.dominio.faturas import competencia_do_vencimento
from apps.nucleo.campos import (
    CampoCategoria,
    CampoData,
    CampoDoUsuario,
    CampoReais,
    FormFinanceiro,
)
from apps.nucleo.tempo import hoje
from apps.recorrencias.models import Responsabilidade

NUMERO_DE_CARTAO = re.compile(r"(?:\d[ .-]?){13,19}")


def sem_numero_de_cartao(texto: str) -> None:
    if NUMERO_DE_CARTAO.search(texto):
        raise ValidationError("Não informe o número do cartão. O sistema não guarda esse dado.")


def texto(rotulo: str, tamanho: int, **kwargs):
    return forms.CharField(
        label=rotulo, max_length=tamanho, validators=[sem_numero_de_cartao], **kwargs
    )


def observacoes():
    return texto("Observações", 1000, required=False, widget=forms.Textarea({"rows": 3}))


class CampoCartao(CampoDoUsuario):
    def __init__(self, **kwargs):
        super().__init__(Cartao.objects.none(), empty_label="Escolha", label="Cartão", **kwargs)

    def limitar(self, usuario, atual: int | None = None) -> None:
        meus = Cartao.objects.do_usuario(usuario)
        self.queryset = meus.filter(arquivado=False) | meus.filter(pk=atual)


class CartaoForm(FormFinanceiro):
    opcionais = ("bandeira", "limite", "limite_disponivel", "observacoes")

    nome = texto("Nome do cartão", 60)
    instituicao = texto("Banco ou instituição", 60)
    dia_fechamento = forms.IntegerField(label="Dia do fechamento", min_value=1, max_value=31)
    dia_vencimento = forms.IntegerField(label="Dia do vencimento", min_value=1, max_value=31)
    bandeira = texto("Bandeira", 30, required=False)
    limite = CampoReais(label="Limite total", required=False)
    limite_disponivel = CampoReais(
        label="Limite disponível informado pelo banco", required=False, aceita_zero=True
    )
    observacoes = observacoes()
    arquivado = forms.BooleanField(
        label="Arquivar", required=False, help_text="Some das novas compras. As faturas continuam."
    )

    def __init__(self, *args, editando=False, **kwargs):
        super().__init__(*args, **kwargs)
        if editando:
            self.fields["dia_fechamento"].help_text = "Mudar os dias só afeta faturas abertas."
        else:
            del self.fields["arquivado"]

    def clean(self):
        dados = super().clean()
        dados.setdefault("arquivado", False)
        return dados


class _ComPrimeiraFatura(FormFinanceiro):
    """Pergunta pelo mês de vencimento, que é o que aparece no aplicativo do banco."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "primeira" not in self.fields:
            return
        inicio = hoje().replace(day=1)
        meses = [somar_meses(inicio, n) for n in range(-1, 13)]
        atual = self.initial.get("primeira")
        if atual and atual not in {f"{m:%Y-%m}" for m in meses}:
            meses.insert(0, hoje().fromisoformat(f"{atual}-01"))
        opcoes = [(f"{m:%Y-%m}", f"Vence em {date_format(m, 'F \\d\\e Y')}") for m in meses]
        campo = self.fields["primeira"]
        campo.choices = [*campo.choices, *opcoes]

    def clean(self):
        dados = super().clean()
        cartao, mes = dados.get("cartao"), dados.get("primeira")
        dados["competencia"] = None
        if cartao and mes:
            dados["competencia"] = competencia_do_vencimento(
                hoje().fromisoformat(f"{mes}-01"), cartao.dia_fechamento, cartao.dia_vencimento
            )
        return dados


class CompraForm(_ComPrimeiraFatura):
    opcionais = ("primeira", "estabelecimento", "responsabilidade", "observacoes")

    descricao = texto("Descrição", 120)
    valor_total = CampoReais(label="Valor total")
    parcelas_total = forms.IntegerField(
        label="Número de parcelas", min_value=1, max_value=99, initial=1
    )
    cartao = CampoCartao()
    categoria = CampoCategoria("despesa", label="Categoria")
    data = CampoData(label="Data da compra", ate_hoje=True)  # type: ignore[assignment]
    primeira = forms.ChoiceField(
        label="Primeira fatura",
        required=False,
        choices=[("", "Automática, pela data da compra")],
        help_text="Mude só se o banco colocou a compra em outra fatura.",
    )
    estabelecimento = texto("Estabelecimento", 80, required=False)
    responsabilidade = forms.ChoiceField(
        label="Responsabilidade", choices=Responsabilidade.choices, initial="pessoal"
    )
    observacoes = observacoes()


class ParcelamentoForm(_ComPrimeiraFatura):
    opcionais = (
        "estabelecimento", "data", "responsabilidade", "custo_informado", "valor_financiado",
        "condicoes", "cotacao_valor", "cotacao_data", "observacoes",
    )  # fmt: skip

    descricao = texto("Nome da compra", 120)
    cartao = CampoCartao()
    categoria = CampoCategoria("despesa", label="Categoria")
    valor_total = CampoReais(label="Valor original da compra")
    parcelas_total = forms.IntegerField(label="Total de parcelas", min_value=1, max_value=99)
    pagas_antes = forms.IntegerField(
        label="Parcelas já pagas",
        min_value=0,
        max_value=98,
        help_text="Não mexem no saldo. Só as que faltam entram nas faturas.",
    )
    valor_parcela = CampoReais(label="Valor de cada parcela")
    primeira = forms.ChoiceField(
        label="Fatura da próxima parcela",
        choices=[("", "Escolha")],
        help_text="Se a fatura já fechou e ainda não foi paga, escolha o mês em que ela vence.",
    )
    estabelecimento = texto("Estabelecimento", 80, required=False)
    data = CampoData(label="Data original da compra", required=False, ate_hoje=True)  # type: ignore[assignment]
    responsabilidade = forms.ChoiceField(
        label="Responsabilidade", choices=Responsabilidade.choices, initial="pessoal"
    )
    custo_informado = texto("Taxa ou custo informado pelo banco", 80, required=False)
    valor_financiado = CampoReais(label="Valor original financiado", required=False)
    condicoes = texto("Condições do parcelamento", 200, required=False)
    cotacao_valor = CampoReais(label="Valor de antecipação informado pelo banco", required=False)
    cotacao_data = CampoData(label="Data dessa consulta", required=False, ate_hoje=True)
    observacoes = observacoes()

    def clean(self):
        dados = super().clean()
        total, pagas = dados.get("parcelas_total"), dados.get("pagas_antes")
        if total and pagas is not None and pagas >= total:
            self.add_error("pagas_antes", "Precisa ser menor que o total de parcelas.")
        if dados.get("cotacao_valor") and not dados.get("cotacao_data"):
            self.add_error("cotacao_data", "Informe quando consultou esse valor.")
        return dados


class PagarFaturaForm(FormFinanceiro):
    valor = CampoReais(label="Valor pago")
    data = CampoData(label="Data do pagamento", ate_hoje=True)  # type: ignore[assignment]
    forma = forms.ChoiceField(label="Forma de pagamento", choices=FormaPagamento.choices)


class AjusteForm(FormFinanceiro):
    tipo = forms.ChoiceField(
        label="O que incluir",
        choices=[c for c in Ajuste.Tipo.choices if c[0] != "antecipacao"],
        widget=forms.RadioSelect,
    )
    valor = CampoReais(label="Valor")
    descricao = texto("Descrição", 120, required=False)


class EstornoForm(FormFinanceiro):
    valor = CampoReais(label="Valor estornado")


class AntecipacaoForm(FormFinanceiro):
    parcelas = forms.TypedMultipleChoiceField(
        label="Quais parcelas", coerce=int, widget=forms.CheckboxSelectMultiple
    )
    valor = CampoReais(label="Valor para antecipar essas parcelas")
    origem = forms.ChoiceField(
        label="Esse valor é",
        choices=[("banco", "O informado pelo banco"), ("estimativa", "Uma estimativa minha")],
        widget=forms.RadioSelect,
    )
    consultado_em = CampoData(label="Data da consulta", ate_hoje=True)
    modo = forms.ChoiceField(
        label="Como o banco cobra",
        choices=[("hora", "Pago na hora"), ("fatura", "Entra na fatura atual")],
        widget=forms.RadioSelect,
    )
    forma = forms.ChoiceField(
        label="Forma de pagamento, se for na hora", choices=FormaPagamento.choices, initial="pix"
    )

    def __init__(self, *args, parcelas, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["parcelas"].choices = [
            (p.numero, f"{p.numero}ª, vence {p.fatura.vencimento:%d/%m/%Y}") for p in parcelas
        ]
