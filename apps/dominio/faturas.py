"""Regras do cartão de crédito. Funções puras, sem banco e sem tela.

A competência é o primeiro dia do mês em que a fatura fecha.
"""

from calendar import monthrange
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from apps.dominio.datas import somar_meses


class SituacaoFatura(StrEnum):
    FUTURA = "futura"
    ABERTA = "aberta"
    FECHADA = "fechada"
    PENDENTE = "pendente"
    PARCIAL = "parcial"
    PAGA = "paga"
    ATRASADA = "atrasada"


def _dia_no_mes(mes: date, dia: int) -> date:
    """Dias 29, 30 e 31 viram o último dia nos meses mais curtos."""
    return mes.replace(day=min(dia, monthrange(mes.year, mes.month)[1]))


def datas_da_fatura(competencia: date, dia_fechamento: int, dia_vencimento: int):
    """Fechamento e vencimento. Vencimento até o dia do fechamento cai no mês seguinte."""
    mes = competencia if dia_vencimento > dia_fechamento else somar_meses(competencia, 1)
    return _dia_no_mes(competencia, dia_fechamento), _dia_no_mes(mes, dia_vencimento)


def competencia_da_compra(data: date, dia_fechamento: int) -> date:
    """Compra no dia do fechamento já vai para a próxima fatura."""
    mes = data.replace(day=1)
    return mes if data < _dia_no_mes(mes, dia_fechamento) else somar_meses(mes, 1)


def competencia_do_vencimento(mes: date, dia_fechamento: int, dia_vencimento: int) -> date:
    """Mês de fechamento da fatura que vence neste mês."""
    return mes if dia_vencimento > dia_fechamento else somar_meses(mes, -1)


def dividir(total: int, vezes: int) -> list[int]:
    """A soma é sempre igual ao total. Os centavos que sobram vão para a primeira."""
    parcela = total // vezes
    return [total - parcela * (vezes - 1)] + [parcela] * (vezes - 1)


@dataclass(frozen=True)
class Encadeada:
    credito: int  # recebido da fatura anterior
    restante: int  # quanto falta pagar, nunca negativo
    excedente: int  # crédito que passa para a próxima


def encadear(faturas: Sequence[tuple[int, int]]) -> list[Encadeada]:
    """Recebe (total, pago) em ordem. O que passar do devido abate a fatura seguinte."""
    saida, credito = [], 0
    for total, pago in faturas:
        falta = total - credito - pago
        saida.append(Encadeada(credito, max(0, falta), max(0, -falta)))
        credito = max(0, -falta)
    return saida


def situacao_fatura(
    *, atual: bool, fechamento: date, vencimento: date, hoje: date, total: int, pago: int,
    restante: int,
) -> SituacaoFatura:  # fmt: skip
    if hoje < fechamento:
        return SituacaoFatura.ABERTA if atual else SituacaoFatura.FUTURA
    if restante == 0:
        return SituacaoFatura.PAGA if pago or total else SituacaoFatura.FECHADA
    if vencimento < hoje:
        return SituacaoFatura.ATRASADA
    return SituacaoFatura.PARCIAL if pago else SituacaoFatura.PENDENTE


@dataclass(frozen=True)
class Simulacao:
    """Compara antecipar com manter. Economia negativa significa que antecipar custa mais."""

    nominal: int
    valor: int
    saldo_depois: int
    livre_depois: int
    essenciais: int

    @property
    def economia(self) -> int:
        return self.nominal - self.valor

    @property
    def custo_extra(self) -> int:
        return max(0, -self.economia)

    @property
    def falta_no_livre(self) -> int:
        return max(0, -self.livre_depois)

    @property
    def falta_nas_essenciais(self) -> int:
        return max(0, self.essenciais - self.saldo_depois)


def simular(
    *, nominal: int, nominal_na_atual: int, valor: int, na_hora: bool, saldo: int, livre: int,
    essenciais: int,
) -> Simulacao:  # fmt: skip
    """Só as parcelas da fatura atual já estavam descontadas do dinheiro livre."""
    return Simulacao(
        nominal=nominal,
        valor=valor,
        saldo_depois=saldo - valor if na_hora else saldo,
        livre_depois=livre - valor + nominal_na_atual,
        essenciais=essenciais,
    )
