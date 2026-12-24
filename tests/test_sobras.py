"""Economia de contas quitadas e seu destino (cenário 9 e regra 13)."""

from datetime import date

import pytest

from apps.caixa.servicos import OperacaoInvalida
from apps.despesas import servicos as despesas
from apps.investimentos.models import Investimento
from apps.reservas import consultas
from apps.reservas.models import Cofre
from apps.sobras import servicos as sobras
from apps.sobras.consultas import sobras as listar
from apps.sobras.models import Destinacao
from tests.apoio import (
    IP,
    destinar,
    estornar_unico,
    investir,
    nova_despesa,
    pagar,
    reserva,
    saldo,
)  # fmt: skip

pytestmark = pytest.mark.django_db
DIA = date(2026, 12, 23)


@pytest.fixture(autouse=True)
def em_dezembro(relogio):
    relogio(DIA)


def quitada(usuario, previsto=20_000, pago=17_500):
    conta = nova_despesa(usuario, previsto, DIA)
    pagar(usuario, conta, pago, quitar=True)
    return conta


def test_cenario_9_uma_destinacao_por_economia(ana):
    conta = quitada(ana)
    antes = saldo(ana)
    assert [(s.economia, s.destinacao) for s in listar(ana)] == [(2_500, None)]
    r = reserva(ana)
    with pytest.raises(OperacaoInvalida, match="economia é de"):
        destinar(ana, conta, 2_501, f"cofre:{r.pk}")
    destinar(ana, conta, 2_500, f"cofre:{r.pk}")
    assert (saldo(ana), consultas.reservado(ana)) == (antes, 2_500)
    for destino in ("livre", "despesas", f"cofre:{r.pk}"):
        with pytest.raises(OperacaoInvalida, match="já foi destinada"):
            destinar(ana, conta, 1, destino)
    sobras.desfazer(ana, Destinacao.objects.get().pk, IP)
    assert consultas.reservado(ana) == 0
    destinar(ana, conta, 1_000, "livre")
    assert consultas.reservado(ana) == 0


def test_economia_sem_sobra_nao_e_destinada(ana):
    conta = quitada(ana)
    nova_despesa(ana, 40_000, DIA)
    with pytest.raises(OperacaoInvalida, match="Não há sobra"):
        destinar(ana, conta, 2_500, "despesas")
    assert not Cofre.objects.exists()
    destinar(ana, conta, 2_500, "livre")


def test_regra_13_economia_diminui_depois_de_destinada(ana):
    conta = quitada(ana)
    d = destinar(ana, conta, 2_500, "despesas")
    dados = {c: getattr(conta, c) for c in despesas.CAMPOS} | {"previsto": 18_500}
    despesas.editar(ana, conta.pk, dados, IP)
    assert [(s.economia, s.excedente) for s in listar(ana)] == [(1_000, 1_500)]
    assert consultas.reservado(ana) == 2_500  # nada muda sem decisão
    sobras.ajustar(ana, d.pk, devolver=True, ip=IP)
    assert (consultas.reservado(ana), listar(ana)[0].excedente) == (1_000, 0)
    despesas.estornar_pagamento(ana, conta.pagamentos.get().pk, IP)
    assert listar(ana)[0].excedente == 1_000
    sobras.ajustar(ana, d.pk, devolver=False, ip=IP)
    assert (consultas.reservado(ana), listar(ana)) == (1_000, [])


def test_economia_investida_e_estornada(ana):
    inv = investir(ana, 100, existia=True)
    conta = quitada(ana)
    destinar(ana, conta, 2_500, f"investimento:{inv.pk}")
    assert saldo(ana) == 50_000 - 17_500 - 2_500
    estornar_unico(ana, inv)
    assert listar(ana)[0].destinacao is None
    d = destinar(ana, conta, 2_500, f"investimento:{inv.pk}")
    sobras.desfazer(ana, d.pk, IP)
    assert (saldo(ana), listar(ana)[0].destinacao) == (32_500, None)


@pytest.mark.parametrize("devolver", [True, False])
def test_desfazer_destino_investido_ja_ajustado(ana, devolver):
    inv = investir(ana, 100, existia=True)
    conta = quitada(ana)
    d = destinar(ana, conta, 2_500, f"investimento:{inv.pk}")
    dados = {c: getattr(conta, c) for c in despesas.CAMPOS} | {"previsto": 18_500}
    despesas.editar(ana, conta.pk, dados, IP)
    sobras.ajustar(ana, d.pk, devolver=devolver, ip=IP)
    sobras.desfazer(ana, d.pk, IP)
    mantido = 0 if devolver else 1_500  # o que a pessoa decidiu manter continua lá
    assert Investimento.objects.get().saldo == 100 + mantido
    assert saldo(ana) == 32_500 - mantido
