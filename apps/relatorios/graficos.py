"""Gráfico de cada relatório, montado com as mesmas linhas da tabela."""

from collections.abc import Callable
from datetime import date

from apps.graficos.barras import Barra, barras
from apps.graficos.base import Grafico
from apps.graficos.colunas import Serie, colunas
from apps.graficos.linha import linha
from apps.relatorios.base import Tabela, nome_do_mes

MAXIMO_DE_BARRAS = 12


def receitas_e_despesas(tabela: Tabela) -> Grafico:
    return entrou_e_saiu([(i.valores[0], i.valores[1], i.valores[2]) for i in tabela.linhas])


def entrou_e_saiu(meses: list[tuple[date, int, int]]) -> Grafico:
    recebido, gasto = [m[1] for m in meses], [m[2] for m in meses]
    return colunas(
        "Receitas e despesas por mês",
        [nome_do_mes(m[0]) for m in meses],
        [
            Serie("Recebido", recebido),
            Serie("Gastos", gasto, "serie-2", recebido, "Gasto acima do recebido"),
        ],
    )


def _categorias(tabela: Tabela) -> Grafico:
    """No período, o limite desenhado é o gasto menos o que passou em cada mês."""
    itens = []
    for i in tabela.linhas[:MAXIMO_DE_BARRAS]:
        nome, gasto, *orcamento = i.valores
        orcado, excesso = orcamento or (None, None)
        itens.append(Barra(nome, gasto, gasto - excesso if excesso else orcado))
    return barras("Despesas por categoria", itens)


def _saldo(tabela: Tabela) -> Grafico:
    return _no_tempo("Saldo no fim de cada mês", tabela, 3, "Saldo")


def _reserva(tabela: Tabela) -> Grafico:
    return _no_tempo("Reserva de emergência no fim de cada mês", tabela, 1, "Reserva")


def _no_tempo(titulo: str, tabela: Tabela, n: int, nome: str) -> Grafico:
    rotulos = [nome_do_mes(i.valores[0]) for i in tabela.linhas]
    return linha(titulo, rotulos, [i.valores[n] for i in tabela.linhas], nome)


def _fluxo(tabela: Tabela) -> Grafico:
    """Um ponto por dia: o saldo depois do último lançamento dele."""
    dias = {i.valores[0]: i.valores[4] for i in tabela.linhas}
    rotulos = [f"{dia:%d/%m/%Y}" for dia in dias]
    return linha("Saldo previsto", rotulos, list(dias.values()), "Saldo previsto", list(dias))


def _somar(tabela: Tabela, titulo: str, nome: str, quando: int, valor: int) -> Grafico:
    meses: dict[date, int] = {}
    for i in tabela.linhas:
        mes = i.valores[quando].replace(day=1)
        meses[mes] = meses.get(mes, 0) + i.valores[valor]
    ordem = sorted(meses)
    return colunas(
        titulo, [nome_do_mes(m) for m in ordem], [Serie(nome, [meses[m] for m in ordem])]
    )


MODELOS: dict[str, Callable[[Tabela], Grafico]] = {
    "receitas-e-despesas": receitas_e_despesas,
    "categorias": _categorias,
    "saldo": _saldo,
    "reserva": _reserva,
    "fluxo": _fluxo,
    "receitas": lambda t: _somar(t, "Recebido por mês", "Recebido", 0, 6),
    "parcelamentos": lambda t: _somar(t, "Parcelas por mês", "Parcelas", 0, 6),
    "faturas": lambda t: _somar(t, "Faturas por mês de vencimento", "Faturas", 2, 4),
}


def grafico_do(nome: str, tabela: Tabela) -> Grafico | None:
    modelo = MODELOS.get(nome)
    return modelo(tabela) if modelo and tabela.linhas else None
