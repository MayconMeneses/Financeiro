"""Só os filtros que fazem sentido em cada relatório aparecem na tela dele."""

from datetime import date
from typing import Any

from django import forms

from apps.caixa.models import FormaPagamento
from apps.cartoes.models import Cartao
from apps.categorias.models import Categoria
from apps.dominio.datas import somar_meses
from apps.nucleo.tempo import hoje
from apps.orcamento.gastos import NO_CARTAO
from apps.recorrencias.models import Responsabilidade, TipoDespesa
from apps.relatorios.base import Relatorio, nome_do_mes

MESES_ATRAS, MESES_A_FRENTE = 60, 24
TODOS = ("", "Todos")


def _ler_mes(texto: str) -> date:
    ano, mes = texto.split("-")
    return date(int(ano), int(mes), 1)


class CampoMes(forms.TypedChoiceField):
    def __init__(self, label: str):
        super().__init__(label=label, coerce=_ler_mes, required=False, empty_value=None)


class FiltroForm(forms.Form):
    de = CampoMes("De")
    ate = CampoMes("Até")
    natureza = forms.ChoiceField(
        label="Receita ou despesa", required=False,
        choices=[("", "As duas"), ("receita", "Receitas"), ("despesa", "Despesas")],
    )  # fmt: skip
    categoria = forms.ModelChoiceField(
        Categoria.objects.none(), label="Categoria", required=False, empty_label="Todas"
    )
    tipo = forms.ChoiceField(
        label="Tipo de despesa", required=False, choices=[TODOS, *TipoDespesa.choices]
    )
    forma = forms.ChoiceField(label="Forma de pagamento", required=False)
    cartao = forms.ModelChoiceField(
        Cartao.objects.none(), label="Cartão", required=False, empty_label="Todos"
    )
    responsabilidade = forms.ChoiceField(
        label="Responsabilidade", required=False, choices=[("", "Todas"), *Responsabilidade.choices]
    )
    situacao = forms.ChoiceField(label="Situação", required=False)

    def __init__(self, dados, *, usuario, relatorio: Relatorio):
        super().__init__(dados)
        for nome in set(self.fields) - set(relatorio.filtros):
            del self.fields[nome]
        campos: dict[str, Any] = self.fields
        atual = hoje().replace(day=1)
        primeiro = 0 if relatorio.futuro else -MESES_ATRAS
        meses = [somar_meses(atual, n) for n in range(primeiro, MESES_A_FRENTE + 1)]
        ordem = meses if relatorio.futuro else meses[::-1]
        for nome in ("de", "ate"):
            if campo := campos.get(nome):
                campo.choices = [(f"{m:%Y-%m}", nome_do_mes(m)) for m in ordem]
        if campo := campos.get("categoria"):
            minhas = Categoria.objects.do_usuario(usuario).select_related("pai").order_by("nome")
            if relatorio.natureza:
                minhas = minhas.filter(natureza=relatorio.natureza)
            campo.queryset = minhas
        if campo := campos.get("cartao"):
            campo.queryset = Cartao.objects.do_usuario(usuario)
        if campo := campos.get("forma"):
            credito = [] if relatorio.natureza == "receita" else [(NO_CARTAO, "Cartão de crédito")]
            campo.choices = [("", "Todas"), *FormaPagamento.choices, *credito]
        if campo := campos.get("situacao"):
            campo.choices = [("", "Todas"), *relatorio.situacoes]

    def clean(self):
        dados = super().clean()
        if dados.get("de") and dados.get("ate") and dados["de"] > dados["ate"]:
            self.add_error("ate", "O fim do período precisa vir depois do início.")
        return dados

    @property
    def descricao(self) -> str:
        """Filtros usados, por extenso, para acompanhar o arquivo exportado."""
        partes = []
        for nome, campo in self.fields.items():
            valor = self.cleaned_data.get(nome)
            if not valor:
                continue
            if isinstance(valor, date):
                texto = nome_do_mes(valor)
            elif isinstance(campo, forms.ModelChoiceField):
                texto = str(valor)
            else:
                texto = str(dict(campo.choices)[valor])  # type: ignore[attr-defined]
            partes.append(f"{campo.label}: {texto}")
        return " · ".join(partes)


def _periodo_padrao(futuro: bool) -> dict[str, date]:
    atual = hoje().replace(day=1)
    if futuro:
        return {"de": atual, "ate": somar_meses(atual, 11)}
    return {"de": somar_meses(atual, -5), "ate": atual}


def ler(dados, usuario, relatorio: Relatorio) -> FiltroForm:
    """Sem período escolhido, a tela já mostra o padrão selecionado."""
    dados = dados.copy()
    for nome, valor in _periodo_padrao(relatorio.futuro).items():
        if nome in relatorio.filtros and not dados.get(nome):
            dados[nome] = f"{valor:%Y-%m}"
    return FiltroForm(dados, usuario=usuario, relatorio=relatorio)
