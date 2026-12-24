from typing import Any

from django import forms

from apps.caixa.models import FormaPagamento
from apps.cartoes.forms import CampoCartao
from apps.categorias.models import Categoria
from apps.importacao.interpretar import DATAS
from apps.nucleo.campos import CampoData, CampoReais, FormFinanceiro


class EnviarForm(FormFinanceiro):
    arquivo = forms.FileField(
        label="Arquivo CSV, Excel (.xlsx) ou PDF",
        help_text="Até 5 MB. O arquivo não fica guardado.",
        widget=forms.FileInput(attrs={"accept": ".csv,.txt,.xlsx,.pdf", "data-maximo": "5"}),
        error_messages={"required": "Escolha um arquivo."},
    )
    cartao = CampoCartao(
        required=False, help_text="Escolha só se o arquivo for a fatura de um cartão."
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["cartao"].empty_label = "Não, é extrato da conta"
        self.fields["cartao"].label = "É a fatura de um cartão?"


def _condicional(campo: forms.Field):
    """Às vezes obrigatório: a tela não o chama de opcional."""
    campo.condicional = True  # type: ignore[attr-defined]
    return campo


def _escolha(rotulo: str, opcoes: list[tuple[str, str]], ajuda: str = "") -> forms.ChoiceField:
    campo = forms.ChoiceField(label=rotulo, choices=opcoes, required=False, help_text=ajuda)
    return _condicional(campo)


class ColunasForm(forms.Form):
    """Diz onde está cada informação. O formato que não dá para deduzir vem em branco."""

    def __init__(self, *args, titulos: list[str], cartao: bool, **kwargs):
        super().__init__(*args, **kwargs)
        colunas = [("", "Não tem")] + [(str(i), t) for i, t in enumerate(titulos)]
        campos: dict[str, forms.Field] = {
            "cabecalho": forms.IntegerField(
                label="Em qual linha estão os títulos das colunas?",
                min_value=0, max_value=100,
                help_text="Só as linhas depois dela são lidas. Use 0 se não houver títulos.",
            ),
            "data": _escolha("Coluna da data", colunas),
            "descricao": _escolha("Coluna da descrição", colunas),
            "valor": _escolha("Coluna do valor", colunas),
        }  # fmt: skip
        if not cartao:
            campos["entrada"] = _escolha(
                "Coluna só de entradas", colunas, "Para arquivos com entradas e saídas separadas."
            )
            campos["saida"] = _escolha("Coluna só de saídas", colunas)
        campos["ordem"] = _escolha(
            "Como a data está escrita", [("", "Escolha"), *DATAS.items()],
            "Confira pela amostra acima.",
        )  # fmt: skip
        campos["ano"] = forms.IntegerField(
            label="Ano da data mais recente, se o arquivo não mostra o ano",
            required=False,
            min_value=2000,
            max_value=2100,
        )
        campos["decimal"] = _escolha(
            "Como os centavos estão escritos",
            [("virgula", "Com vírgula: 1.234,56"), ("ponto", "Com ponto: 1,234.56")],
        )
        campos["sinal"] = _escolha(
            "O que é saída de dinheiro",
            [
                ("", "Escolha"),
                ("negativo", "Valores negativos (-50,00)"),
                ("positivo", "Valores positivos (50,00)"),
            ],
            "Em faturas de cartão, a compra costuma ser positiva." if cartao else "",
        )
        self.fields.update(campos)

    def clean(self) -> dict[str, Any]:
        dados = super().clean() or {}
        mapa: dict[str, Any] = {"cabecalho": dados.get("cabecalho") or 0, "ano": dados.get("ano")}
        for campo in ("data", "descricao", "valor", "entrada", "saida"):
            mapa[campo] = int(dados[campo]) if dados.get(campo) else None
        for campo in ("ordem", "decimal", "sinal"):
            mapa[campo] = dados.get(campo, "")
        separadas = [c for c in ("entrada", "saida") if mapa[c] is not None]
        if mapa["data"] is None:
            self.add_error("data", "Escolha a coluna da data.")
        if mapa["valor"] is None and not separadas:
            self.add_error("valor", "Escolha a coluna do valor.")
        if mapa["valor"] is not None and separadas:
            self.add_error("valor", "Use a coluna do valor ou as separadas, não as duas.")
        if not mapa["ordem"]:
            self.add_error("ordem", "Escolha como a data está escrita.")
        if mapa["valor"] is not None and not mapa["sinal"]:
            self.add_error("sinal", "Escolha o que é saída.")
        usadas = [mapa[c] for c in ("data", "descricao", "valor", "entrada", "saida")]
        usadas = [c for c in usadas if c is not None]
        if len(usadas) != len(set(usadas)):
            raise forms.ValidationError("Cada coluna só pode ser usada uma vez.")
        return {"mapa": mapa}


class LinhaForm(forms.Form):
    """Uma linha da prévia. A regra de cada destino é conferida em destinos.py."""

    escolha = forms.ChoiceField(label="O que fazer")
    categoria = forms.ModelChoiceField(
        Categoria.objects.none(), label="Categoria", required=False, empty_label="Sem categoria"
    )
    descricao = forms.CharField(label="Descrição", max_length=120)
    data = CampoData(label="Data")  # type: ignore[assignment]
    valor = CampoReais(label="Valor", aceita_negativo=True, help_text="Negativo é saída.")
    forma = forms.ChoiceField(label="Forma", choices=FormaPagamento.choices)

    def __init__(self, *args, escolhas, categorias, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["escolha"].choices = escolhas
        _condicional(self.fields["categoria"])
        self.fields["categoria"].queryset = categorias
        # Uma consulta para a página toda, e não uma por linha.
        self.fields["categoria"].widget.choices = [
            ("", "Sem categoria"), *((c.pk, str(c)) for c in categorias)
        ]  # fmt: skip

    @property
    def corrigir(self) -> bool:
        return any(c in self.errors for c in ("descricao", "data", "valor", "forma"))
