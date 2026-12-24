"""Cenário 8 e as regras de divisão e reembolso."""

import pytest

from apps.caixa.models import Movimento
from apps.caixa.servicos import OperacaoInvalida
from apps.cartoes.servicos import compras
from apps.despesas import servicos as despesas
from apps.familia import servicos as familia
from apps.familia.models import Divisao
from apps.painel.resumo import resumir
from apps.receitas.models import Recebimento
from tests.apoio import (
    IP,
    atual,
    dividir,
    nova_compra,
    nova_despesa,
    pagar,
    pessoa,
    reembolsar,
    saldo,
)  # fmt: skip

pytestmark = pytest.mark.django_db


def campos(conta, **troca):
    return {c: getattr(conta, c) for c in despesas.CAMPOS} | troca


def test_cenario_8_reembolso_liquida_sem_virar_receita(ana):
    conta = nova_despesa(ana, 20_000)
    divisao = dividir(ana, conta, 8_000)
    pagar(ana, conta, 20_000)
    assert (saldo(ana), divisao.pendente) == (30_000, 8_000)
    reembolsar(ana, divisao, 3_000)
    assert Divisao.objects.get().pendente == 5_000
    reembolsar(ana, divisao, 5_000)
    assert (Divisao.objects.get().pendente, saldo(ana)) == (0, 38_000)
    assert not Recebimento.objects.exists()
    assert set(Movimento.objects.values_list("tipo", flat=True)) == {"pagamento", "reembolso"}
    assert resumir(ana)["recebido_no_mes"] == 0
    with pytest.raises(OperacaoInvalida, match="passa do que ainda falta"):
        reembolsar(ana, divisao, 1)


def test_reembolso_pendente_nao_aumenta_o_dinheiro_livre(ana):
    conta = nova_despesa(ana, 20_000)
    antes = resumir(ana)["livre"].total
    dividir(ana, conta, 8_000)
    assert resumir(ana)["livre"].total == antes == 30_000


def test_estornar_reembolso(ana):
    divisao = dividir(ana, nova_despesa(ana, 20_000), 8_000)
    reembolso = reembolsar(ana, divisao, 8_000)
    familia.estornar_reembolso(ana, reembolso.pk, IP)
    assert (saldo(ana), Divisao.objects.get().pendente) == (50_000, 8_000)
    r = resumir(ana)
    assert (r["recebido_no_mes"], r["pago_no_mes"]) == (0, 0)
    with pytest.raises(OperacaoInvalida, match="já foi estornado"):
        familia.estornar_reembolso(ana, reembolso.pk, IP)
    with pytest.raises(OperacaoInvalida, match="histórico"):
        familia.remover(ana, divisao.pk, IP)


def test_outra_pessoa_pagou_vira_divida_da_minha_parte(ana):
    dados = campos(nova_despesa(ana, 1_000), previsto=12_000, descricao="Energia")
    conta = familia.registrar_paga_por(
        ana, dados, pessoa=pessoa(ana), total=20_000, chave=pessoa(ana).pk and _chave(), ip=IP
    )
    assert (saldo(ana), atual(ana, conta).restante) == (50_000, 12_000)
    divisao = conta.divisoes.get()
    assert (divisao.valor, divisao.pendente) == (8_000, 0)
    pagar(ana, conta, 12_000)
    assert saldo(ana) == 38_000
    with pytest.raises(OperacaoInvalida, match="já vale só a sua parte"):
        dividir(ana, conta, 100, pessoa(ana, "Maria"))
    with pytest.raises(OperacaoInvalida, match="total da conta"):
        familia.registrar_paga_por(
            ana, dados, pessoa=pessoa(ana), total=11_999, chave=_chave(), ip=IP
        )


def _chave():
    from uuid import uuid4

    return uuid4()


def test_limites_da_divisao(ana):
    conta = nova_despesa(ana, 20_000)
    divisao = dividir(ana, conta, 8_000)
    assert dividir(ana, conta, 9_000).pk == divisao.pk  # a mesma pessoa só atualiza
    with pytest.raises(OperacaoInvalida, match="soma das partes"):
        dividir(ana, conta, 11_001, pessoa(ana, "Maria"))
    with pytest.raises(OperacaoInvalida, match="parte das outras"):
        despesas.editar(ana, conta.pk, campos(conta, previsto=8_999), IP)
    reembolsar(ana, divisao, 5_000)
    with pytest.raises(OperacaoInvalida, match="já reembolsou"):
        dividir(ana, conta, 4_999)
    for acao in (despesas.cancelar, despesas.excluir):
        with pytest.raises(OperacaoInvalida):
            acao(ana, conta.pk, IP)
    with pytest.raises(OperacaoInvalida, match="já existe"[1:]):
        familia.salvar_pessoa(ana, None, nome="JOÃO", arquivada=False, ip=IP)


def test_compra_no_cartao_dividida(ana):
    c = nova_compra(ana, 30_000, 3)
    divisao = dividir(ana, c, 15_000)
    dados = {x: getattr(c, x) for x in compras.CAMPOS} | {"valor_total": 14_000}
    with pytest.raises(OperacaoInvalida, match="parte das outras"):
        compras.editar(ana, c.pk, dados, primeira=None, valor_parcela=None, ip=IP)
    reembolso = reembolsar(ana, divisao, 15_000)
    with pytest.raises(OperacaoInvalida, match="reembolso"):
        compras.cancelar(ana, c.pk, IP)
    familia.estornar_reembolso(ana, reembolso.pk, IP)
    compras.cancelar(ana, c.pk, IP)
    assert Divisao.objects.get().pendente == 0
