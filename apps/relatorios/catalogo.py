"""Os 14 relatórios. Cada um declara os filtros que aceita."""

from apps.nucleo.templatetags.financas import FATURAS
from apps.relatorios.base import Relatorio
from apps.relatorios.fontes import cartoes, economia, evolucao, gastos, guardado, previsto

PERIODO = ("de", "ate")
DOS_GASTOS = (*PERIODO, "categoria", "tipo", "forma", "cartao", "responsabilidade", "situacao")
_nomes = gastos.DOS_FATOS
SITUACOES_DOS_GASTOS = tuple(
    (s, _nomes[s])
    for s in ("pendente", "atrasada", "parcial", "paga", "no_cartao", "antecipada", "estornada")
)
SITUACOES_DAS_CONTAS = (
    ("prevista", "Prevista"), ("pendente", "Pendente"), ("atrasada", "Atrasada"),
    ("parcial", "Em parte"), ("recebida", "Recebida"), ("paga", "Paga"),
    ("cancelada", "Cancelada"),
)  # fmt: skip

RELATORIOS = {
    r.nome: r
    for r in (
        Relatorio(
            "receitas", "Receitas mensais", "O que entrou, recebimento a recebimento.",
            gastos.receitas, (*PERIODO, "categoria", "forma"), natureza="receita",
        ),
        Relatorio(
            "despesas", "Despesas mensais", "Cada gasto do período, em conta ou no cartão.",
            gastos.despesas, DOS_GASTOS, situacoes=SITUACOES_DOS_GASTOS,
        ),
        Relatorio(
            "receitas-e-despesas", "Receitas e despesas", "Recebido, gasto e resultado do mês.",
            gastos.receitas_e_despesas, PERIODO,
        ),
        Relatorio(
            "categorias", "Despesas por categoria", "Onde o dinheiro foi e o que passou do limite.",
            gastos.categorias, DOS_GASTOS, situacoes=SITUACOES_DOS_GASTOS,
        ),
        Relatorio(
            "previsto", "Previsto e realizado", "O que estava previsto e o que aconteceu.",
            previsto.previsto,
            (*PERIODO, "natureza", "categoria", "responsabilidade", "situacao"),
            natureza="", situacoes=SITUACOES_DAS_CONTAS,
        ),
        Relatorio(
            "saldo", "Evolução do saldo", "O saldo no fim de cada mês.", evolucao.saldo, PERIODO
        ),
        Relatorio(
            "reserva", "Evolução da reserva", "Quanto estava guardado no fim de cada mês.",
            evolucao.reserva, PERIODO,
        ),
        Relatorio(
            "parcelamentos", "Parcelamentos futuros", "Parcelas que ainda vão vencer.",
            cartoes.parcelas, (*PERIODO, "categoria", "cartao", "responsabilidade"), futuro=True,
        ),
        Relatorio(
            "faturas", "Faturas de cartão", "Total, pago e em aberto de cada fatura.",
            cartoes.faturas, (*PERIODO, "cartao", "situacao"), situacoes=tuple(FATURAS.items()),
        ),
        Relatorio(
            "economia", "Economia identificada", "Contas quitadas por menos e antecipações.",
            economia.economia, (*PERIODO, "categoria", "responsabilidade"),
        ),
        Relatorio(
            "reembolsos", "Reembolsos pendentes", "O que outras pessoas ainda devem a você.",
            economia.reembolsos, ("categoria",),
        ),
        Relatorio(
            "objetivos", "Objetivos financeiros", "Meta, guardado e previsão de cada objetivo.",
            guardado.objetivos,
        ),
        Relatorio(
            "investimentos", "Investimentos", "Aplicado, rendimento informado e saldo.",
            guardado.investimentos,
        ),
        Relatorio(
            "fluxo", "Fluxo de caixa projetado", "Como o saldo deve ficar daqui em diante.",
            evolucao.fluxo, ("ate",), futuro=True,
        ),
    )
}  # fmt: skip
