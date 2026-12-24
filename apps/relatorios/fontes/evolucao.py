"""Saldo e dinheiro guardado no fim de cada mês, e o fluxo de caixa projetado."""

from apps.caixa.consultas import saldo_por_mes
from apps.dominio.datas import limites_do_mes
from apps.nucleo.tempo import hoje
from apps.painel.resumo import resumir
from apps.planejamento.projecao import projetar
from apps.relatorios.base import Coluna, Linha, Tabela, Tipo, negativo
from apps.reservas.historico import guardado_por_mes


def saldo(usuario, filtros: dict) -> Tabela:
    ate = min(filtros["ate"], hoje().replace(day=1))
    linhas = [
        Linha((m.mes, m.entradas, m.saidas, m.saldo), alerta=negativo(m.saldo, "Saldo negativo:"))
        for m in saldo_por_mes(usuario, filtros["de"], ate)
    ]
    colunas = [
        Coluna("Mês", Tipo.MES), Coluna("Entradas", Tipo.DINHEIRO),
        Coluna("Saídas", Tipo.DINHEIRO), Coluna("Saldo no fim", Tipo.DINHEIRO),
    ]  # fmt: skip
    notas = [
        "Começa no mês do saldo inicial que você informou. No mês atual, vale o saldo de hoje.",
        "Entradas e saídas são o dinheiro que passou pela conta, incluindo fatura paga, "
        "reembolso, aplicação e resgate.",
    ]
    return Tabela(colunas, linhas, [], notas)


def reserva(usuario, filtros: dict) -> Tabela:
    ate = min(filtros["ate"], hoje().replace(day=1))
    linhas = [
        Linha((m.mes, m.reserva, m.objetivos, m.outros, m.total))
        for m in guardado_por_mes(usuario, filtros["de"], ate)
    ]
    colunas = [
        Coluna("Mês", Tipo.MES), Coluna("Reserva de emergência", Tipo.DINHEIRO),
        Coluna("Objetivos", Tipo.DINHEIRO), Coluna("Sem finalidade", Tipo.DINHEIRO),
        Coluna("Total guardado", Tipo.DINHEIRO),
    ]  # fmt: skip
    notas = [
        "Soma o que está reservado no saldo e o que está separado ou investido. Investimento "
        "sem finalidade definida tem coluna própria.",
    ]
    return Tabela(colunas, linhas, [], notas)


def fluxo(usuario, filtros: dict) -> Tabela:
    resumo = resumir(usuario)
    ate = limites_do_mes(filtros["ate"])[1]
    passos = projetar(resumo, ate)
    linhas = [
        Linha(
            (p.data, p.descricao, p.entrada or None, p.saida or None, p.saldo, p.garantido),
            alerta=negativo(p.saldo),
        )
        for p in passos
    ]
    atual = resumo["livre"].saldo
    fim = passos[-1] if passos else None
    total = Linha(
        (
            None, "Fim do período", sum(p.entrada for p in passos), sum(p.saida for p in passos),
            fim.saldo if fim else atual, fim.garantido if fim else atual,
        ),
        alerta=negativo(fim.saldo) if fim else "",
    )  # fmt: skip
    inicio = Linha((hoje(), "Saldo de hoje", None, None, atual, atual), alerta=negativo(atual))
    colunas = [
        Coluna("Data", Tipo.DATA), Coluna("Lançamento"),
        Coluna("Entrada prevista", Tipo.DINHEIRO), Coluna("Saída prevista", Tipo.DINHEIRO),
        Coluna("Saldo previsto", Tipo.DINHEIRO),
        Coluna("Sem as receitas", Tipo.DINHEIRO),
    ]  # fmt: skip
    notas = [
        "“Sem as receitas” é o saldo se nenhuma receita prevista entrar.",
        "É previsão, não saldo. Considera contas em aberto, faturas, contas que se repetem e "
        "receitas previstas já cadastradas. O que está atrasado conta hoje.",
        "Gastos do dia a dia que ainda não foram lançados e reembolsos pendentes não entram.",
    ]
    return Tabela(colunas, [inicio, *linhas], [total], notas)
