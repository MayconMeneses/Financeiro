"""Barras horizontais. Os nomes ficam em texto comum, para caber em qualquer tela."""

from dataclasses import dataclass

from apps.graficos.base import Grafico, reais

COMPRIMENTO = 300


@dataclass(frozen=True)
class Barra:
    nome: str
    valor: int
    limite: int | None = None
    anterior: int | None = None  # valor do outro período, na comparação


def barras(titulo: str, itens: list[Barra], *, nomes=("Valor", "Limite"), **extra) -> Grafico:
    maior = max([1, *(v for i in itens for v in (i.valor, i.limite or 0, i.anterior or 0))])

    def medida(valor: int) -> int:
        return max(0, valor) * COMPRIMENTO // maior

    linhas = []
    for i in itens:
        passou = max(0, i.valor - i.limite) if i.limite is not None else 0
        dentro = medida(i.valor - passou)
        fora = max(3, medida(i.valor) - dentro) if passou else 0
        linhas.append(
            {
                "nome": i.nome, "texto": reais(i.valor), "dentro": dentro, "fora": fora,
                "inicio_fora": min(dentro, COMPRIMENTO - fora),
                "limite": medida(i.limite) if i.limite else None,
                "de": f"de {reais(i.limite)}" if i.limite is not None else "",
                "passou": f"{reais(passou)} acima do limite" if passou else "",
                "anterior": medida(i.anterior) if i.anterior is not None else None,
                "texto_anterior": reais(i.anterior) if i.anterior is not None else "",
            }
        )  # fmt: skip
    com_segundo = any(i.limite is not None or i.anterior is not None for i in itens)
    tabela = []
    for i in itens:
        segundo = i.anterior if i.anterior is not None else i.limite
        extra_ = [reais(segundo) if segundo is not None else ""] if com_segundo else []
        tabela.append([i.nome, reais(i.valor), *extra_])
    return Grafico(
        "barras", titulo, {"itens": linhas}, linhas=tabela,
        cabecalho=["Categoria", *(nomes if com_segundo else nomes[:1])], **extra,
    )  # fmt: skip
