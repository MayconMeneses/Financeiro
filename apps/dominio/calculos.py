"""Fonte única das regras financeiras. Funções puras, sem banco e sem tela."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum
from statistics import median

DIAS_SEM_RECEBIMENTO = 30
MESES_DA_RENDA = 6
MESES_MINIMOS_DA_RENDA = 3


class Situacao(StrEnum):
    PENDENTE = "pendente"
    PARCIAL = "parcial"
    PAGA = "paga"
    ATRASADA = "atrasada"
    CANCELADA = "cancelada"
    PREVISTA = "prevista"
    RECEBIDA = "recebida"


def situacao_despesa(
    previsto: int, pago: int, vencimento: date, hoje: date, *, quitada: bool, cancelada: bool
) -> Situacao:
    if cancelada:
        return Situacao.CANCELADA
    if quitada or pago >= previsto:
        return Situacao.PAGA
    if vencimento < hoje:
        return Situacao.ATRASADA
    return Situacao.PARCIAL if pago else Situacao.PENDENTE


def situacao_receita(previsto: int, recebido: int, *, encerrada: bool, cancelada: bool) -> Situacao:
    if cancelada:
        return Situacao.CANCELADA
    if encerrada or recebido >= previsto:
        return Situacao.RECEBIDA
    return Situacao.PARCIAL if recebido else Situacao.PREVISTA


def restante(previsto: int, realizado: int, *, fechada: bool) -> int:
    """Quanto ainda falta. Lançamento quitado ou cancelado não deixa pendência."""
    return 0 if fechada else max(0, previsto - realizado)


def diferenca(previsto: int, realizado: int, *, fechada: bool) -> int:
    """Economia (positiva) ou excesso (negativo). Só existe economia em conta quitada."""
    if realizado > previsto or fechada:
        return previsto - realizado
    return 0


def saldo(inicial: int, data_inicial: date, movimentos: Sequence[tuple[date, int]]) -> int:
    """Movimentos anteriores à data do saldo inicial já estão dentro dele."""
    return inicial + sum(valor for data, valor in movimentos if data >= data_inicial)


def horizonte(hoje: date, recebimentos_previstos: Sequence[date]) -> tuple[date, bool]:
    """Data até onde as contas são reservadas, e se ela vem de um recebimento previsto."""
    futuros = [d for d in recebimentos_previstos if d > hoje]
    if futuros:
        return min(futuros), True
    return hoje + timedelta(days=DIAS_SEM_RECEBIMENTO), False


@dataclass(frozen=True)
class DinheiroLivre:
    """Regra A. Cada parcela é exibida, para o valor poder ser conferido."""

    saldo: int
    atrasadas: int = 0
    a_vencer: int = 0
    faturas: int = 0
    orcamento_essencial: int = 0
    reservado: int = 0

    @property
    def comprometido(self) -> int:
        return (
            self.atrasadas
            + self.a_vencer
            + self.faturas
            + self.orcamento_essencial
            + self.reservado
        )

    @property
    def total(self) -> int:
        return self.saldo - self.comprometido


@dataclass(frozen=True)
class Orientacao:
    """Regra F: o valor exato para voltar a sobrar e para guardar a meta do mês."""

    sobra: int
    falta_para_fechar: int
    falta_para_meta: int

    @property
    def estourou(self) -> bool:
        return self.falta_para_fechar > 0


def orientar(livre: int, meta: int, guardado: int = 0) -> Orientacao:
    """`guardado` é o que já foi guardado no mês: conta para a meta, não para as contas."""
    return Orientacao(
        sobra=max(0, livre),
        falta_para_fechar=max(0, -livre),
        falta_para_meta=max(0, -livre, meta - livre - max(0, guardado)),
    )


def renda_de_referencia(totais_por_mes: Sequence[int]) -> int | None:
    """Estimativa conservadora: o menor entre a média e a mediana dos últimos meses completos.

    Devolve None quando o histórico é insuficiente.
    """
    recentes = list(totais_por_mes)[-MESES_DA_RENDA:]
    if len(recentes) < MESES_MINIMOS_DA_RENDA:
        return None
    return min(sum(recentes) // len(recentes), int(median(recentes)))
