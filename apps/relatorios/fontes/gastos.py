"""Receitas e despesas. Os gastos vêm da mesma fonte do orçamento."""

from collections import defaultdict
from datetime import date

from apps.dominio.datas import limites_do_mes, somar_meses
from apps.nucleo.templatetags.financas import SITUACOES
from apps.orcamento.consultas import Item, montar, total_gasto
from apps.orcamento.gastos import NO_CARTAO, Fato, fatos
from apps.receitas.models import Recebimento
from apps.recorrencias.models import Responsabilidade, TipoDespesa
from apps.relatorios.base import (
    Coluna,
    Linha,
    Tabela,
    Tipo,
    acima,
    confere,
    da_categoria,
    negativo,
)

DOS_FATOS = {
    **SITUACOES, "no_cartao": "No cartão", "antecipada": "Antecipada", "estornada": "Estornada",
}  # fmt: skip
SO_SUA_PARTE = (
    "Vale só a sua parte. Compra parcelada conta uma parcela por mês, a partir da compra. "
    "Pagar a fatura não é uma nova despesa. Contas canceladas não entram."
)
SEM_TIPO = "Compras no cartão não têm tipo de despesa e ficam fora deste filtro."


def meses_entre(primeiro: date, ultimo: date) -> list[date]:
    meses = []
    while primeiro <= ultimo:
        meses.append(primeiro)
        primeiro = somar_meses(primeiro, 1)
    return meses


def filtrados(usuario, filtros: dict) -> list[Fato]:
    return [
        f
        for f in fatos(usuario, filtros["de"], filtros["ate"])
        if da_categoria(filtros, f.categoria)
        and confere(
            filtros, tipo=f.tipo, forma=f.forma, cartao=f.cartao,
            responsabilidade=f.responsabilidade, situacao=f.situacao,
        )
    ]  # fmt: skip


def por_mes(usuario, lista: list[Fato]) -> dict[date, list[Item]]:
    """Agrupa como a tela do orçamento, mês a mês."""
    meses = defaultdict(list)
    for fato in lista:
        meses[fato.mes].append(fato)
    return {mes: montar(usuario, mes, do_mes) for mes, do_mes in sorted(meses.items())}


def recebidos(usuario, de: date, ate: date):
    return (
        Recebimento.objects.do_usuario(usuario)
        .filter(estornado=False, data__range=(de, limites_do_mes(ate)[1]))
        .select_related("receita__categoria__pai", "movimento")
        .order_by("data", "id")
    )


def receitas(usuario, filtros: dict) -> Tabela:
    lista = [
        r
        for r in recebidos(usuario, filtros["de"], filtros["ate"])
        if da_categoria(filtros, r.receita.categoria) and confere(filtros, forma=r.movimento.forma)
    ]
    linhas = [
        Linha(
            (r.data.replace(day=1), r.data, r.receita.descricao, r.receita.origem,
             str(r.receita.categoria), r.movimento.get_forma_display(), r.valor),
            alvo=("receitas:detalhe", r.receita_id),
        )
        for r in lista
    ]  # fmt: skip
    colunas = [
        Coluna("Mês", Tipo.MES), Coluna("Recebido em", Tipo.DATA), Coluna("Descrição"),
        Coluna("Origem"), Coluna("Categoria"), Coluna("Como recebeu"),
        Coluna("Valor", Tipo.DINHEIRO),
    ]  # fmt: skip
    total = Linha(("Total recebido", *[""] * 5, sum(r.valor for r in lista)))
    notas = ["Só o que entrou de fato. Previsões, estornos e reembolsos não entram."]
    return Tabela(colunas, linhas, [total], notas)


def despesas(usuario, filtros: dict) -> Tabela:
    lista = filtrados(usuario, filtros)
    linhas = [
        Linha(
            (f.data, f.descricao, str(f.categoria),
             dict(TipoDespesa.choices).get(f.tipo, ""),
             str(f.cartao) if f.cartao else dict(_formas())[f.forma],
             dict(Responsabilidade.choices)[f.responsabilidade], DOS_FATOS[f.situacao],
             f.gasto.gasto, f.gasto.lancado, f.valor),
            alvo=f.alvo,
        )
        for f in lista
    ]  # fmt: skip
    total = sum(total_gasto(itens) for itens in por_mes(usuario, lista).values())
    vazias = [""] * 6
    totais = []
    if sobra := total - sum(f.valor for f in lista):
        # A tela do orçamento não mostra gasto negativo: a diferença fica à vista.
        totais.append(Linha(("Crédito maior que o gasto da categoria", *vazias, "", "", sobra)))
    feito, aberto = (
        sum(f.gasto.gasto for f in lista), sum(f.gasto.lancado for f in lista),
    )  # fmt: skip
    totais.append(Linha(("Total", *vazias, feito, aberto, total)))
    colunas = [
        Coluna("Data", Tipo.DATA), Coluna("Descrição"),
        Coluna("Categoria"), Coluna("Tipo"), Coluna("Pago com"), Coluna("Responsabilidade"),
        Coluna("Situação"), Coluna("Já gasto", Tipo.DINHEIRO),
        Coluna("A pagar", Tipo.DINHEIRO), Coluna("Total", Tipo.DINHEIRO),
    ]  # fmt: skip
    return Tabela(colunas, linhas, totais, _notas(filtros))


def _formas():
    from apps.caixa.models import FormaPagamento

    return [*FormaPagamento.choices, (NO_CARTAO, "Cartão de crédito")]


def _notas(filtros: dict) -> list[str]:
    return [SO_SUA_PARTE, SEM_TIPO] if filtros.get("tipo") else [SO_SUA_PARTE]


def receitas_e_despesas(usuario, filtros: dict) -> Tabela:
    de, ate = filtros["de"], filtros["ate"]
    entrou: dict[date, int] = defaultdict(int)
    for r in recebidos(usuario, de, ate):
        entrou[r.data.replace(day=1)] += r.valor
    gastos = {m: total_gasto(i) for m, i in por_mes(usuario, fatos(usuario, de, ate)).items()}
    linhas = []
    for mes in meses_entre(de, ate):
        resultado = entrou[mes] - gastos.get(mes, 0)
        linhas.append(
            Linha(
                (mes, entrou[mes], gastos.get(mes, 0), resultado),
                alerta=negativo(resultado, "Gastou mais do que recebeu:"),
            )
        )
    recebido, gasto = sum(entrou.values()), sum(gastos.values())
    total = Linha(
        ("Total", recebido, gasto, recebido - gasto),
        alerta=negativo(recebido - gasto, "Gastou mais do que recebeu:"),
    )
    colunas = [
        Coluna("Mês", Tipo.MES), Coluna("Recebido", Tipo.DINHEIRO),
        Coluna("Gastos", Tipo.DINHEIRO), Coluna("Resultado", Tipo.DINHEIRO),
    ]  # fmt: skip
    notas = [
        SO_SUA_PARTE,
        "O resultado não é o saldo: a compra no cartão conta no mês dela, e não quando a fatura "
        "é paga.",
    ]
    return Tabela(colunas, linhas, [total], notas)


def categorias(usuario, filtros: dict) -> Tabela:
    lista = filtrados(usuario, filtros)
    # Comparar com o orçamento só faz sentido com todos os gastos da categoria.
    parcial = any(
        filtros.get(n) for n in ("tipo", "forma", "cartao", "responsabilidade", "situacao")
    )
    somas: dict[int, list] = {}
    meses = por_mes(usuario, lista)
    if not parcial and not filtros.get("categoria"):
        for mes in meses_entre(filtros["de"], filtros["ate"]):
            meses.setdefault(mes, montar(usuario, mes, []))
    for itens in meses.values():
        for item in itens:
            soma = somas.setdefault(item.categoria.pk, [item.categoria, 0, 0, 0])
            soma[1] += item.linha.gasto.usado
            soma[2] += item.linha.orcado or 0
            soma[3] += item.linha.excesso
    ordem = sorted(somas.values(), key=lambda s: (-s[1], str(s[0]).casefold()))
    colunas = [Coluna("Categoria"), Coluna("Gastos", Tipo.DINHEIRO)]
    total = sum(s[1] for s in ordem)
    if parcial:
        linhas = [Linha((str(c), gasto)) for c, gasto, _, _ in ordem]
        return Tabela(colunas, linhas, [Linha(("Total", total))], _notas(filtros))
    colunas += [Coluna("Orçado", Tipo.DINHEIRO), Coluna("Acima do limite", Tipo.DINHEIRO)]
    linhas = [
        Linha((str(c), gasto, orcado or None, excesso or None), alerta=acima(excesso))
        for c, gasto, orcado, excesso in ordem
    ]
    passou = sum(s[3] for s in ordem)
    totais = [Linha(("Total", total, sum(s[2] for s in ordem), passou), alerta=acima(passou))]
    notas = [*_notas(filtros), "O excesso é somado mês a mês: a folga de um mês não cobre outro."]
    return Tabela(colunas, linhas, totais, notas)
