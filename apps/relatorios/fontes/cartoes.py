"""Parcelas que ainda vão vencer e faturas."""

from apps.cartoes.consultas import extratos, parcelamentos
from apps.dominio.datas import limites_do_mes
from apps.nucleo.templatetags.financas import FATURAS
from apps.nucleo.tempo import hoje
from apps.relatorios.base import Coluna, Linha, Tabela, Tipo, confere, da_categoria


def parcelas(usuario, filtros: dict) -> Tabela:
    """Mesma base da tela de parcelamentos. A parcela de fatura vencida conta no mês atual."""
    atual = hoje().replace(day=1)
    itens = []
    for p in parcelamentos(usuario, extratos(usuario), parcelas_total__gt=1):
        c = p.compra
        if not da_categoria(filtros, c.categoria) or not confere(
            filtros, cartao=c.cartao, responsabilidade=c.responsabilidade
        ):
            continue
        for parcela in p.pendentes:
            mes = max(atual, parcela.fatura.vencimento.replace(day=1))
            if filtros["de"] <= mes <= filtros["ate"]:
                itens.append((mes, parcela.fatura.vencimento, c, parcela))
    itens.sort(key=lambda i: (i[1], i[2].descricao, i[2].pk))
    linhas = [
        Linha(
            (mes, vencimento, c.descricao, str(c.cartao), str(c.categoria),
             f"{p.numero} de {c.parcelas_total}", p.valor),
            alvo=("cartoes:compra", c.pk),
        )
        for mes, vencimento, c, p in itens
    ]  # fmt: skip
    colunas = [
        Coluna("Mês", Tipo.MES), Coluna("Vencimento", Tipo.DATA), Coluna("Compra"),
        Coluna("Cartão"), Coluna("Categoria"), Coluna("Parcela"), Coluna("Valor", Tipo.DINHEIRO),
    ]  # fmt: skip
    total = Linha(("Total", *[""] * 5, sum(i[3].valor for i in itens)))
    notas = [
        "Só compras parceladas com parcelas em aberto, pelo valor inteiro. Parcelas antecipadas "
        "e compras canceladas não entram.",
    ]
    return Tabela(colunas, linhas, [total], notas)


def faturas(usuario, filtros: dict) -> Tabela:
    fim = limites_do_mes(filtros["ate"])[1]
    lista = [
        e
        for e in extratos(usuario)
        if filtros["de"] <= e.fatura.vencimento <= fim
        and (e.total or e.pago or e.restante)
        and confere(filtros, cartao=e.fatura.cartao, situacao=e.situacao)
    ]
    lista.sort(key=lambda e: (e.fatura.vencimento, str(e.fatura.cartao)))
    linhas = [
        Linha(
            (str(e.fatura.cartao), e.fatura.fechamento, e.fatura.vencimento, FATURAS[e.situacao],
             e.total, e.pago, e.restante),
            alerta="Fatura atrasada" if e.situacao == "atrasada" else "",
            alvo=("cartoes:fatura", e.fatura.pk),
        )
        for e in lista
    ]  # fmt: skip
    colunas = [
        Coluna("Cartão"), Coluna("Fechamento", Tipo.DATA), Coluna("Vencimento", Tipo.DATA),
        Coluna("Situação"), Coluna("Total", Tipo.DINHEIRO), Coluna("Pago", Tipo.DINHEIRO),
        Coluna("Falta pagar", Tipo.DINHEIRO),
    ]  # fmt: skip
    total = Linha(
        ("Total", "", "", "", sum(e.total for e in lista), sum(e.pago for e in lista),
         sum(e.restante for e in lista))
    )  # fmt: skip
    notas = [
        "O total já desconta estornos. Quando uma fatura é paga a mais, o crédito abate a "
        "seguinte, e por isso total menos pago pode ser diferente do que falta.",
    ]
    return Tabela(colunas, linhas, [total], notas)
