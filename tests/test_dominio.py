"""Regras puras: dinheiro, datas e cálculos."""

from datetime import date

import pytest

from apps.dominio import calculos as c
from apps.dominio.datas import ocorrencias, somar_meses
from apps.dominio.dinheiro import MAXIMO, escrever_reais, ler_reais

DIA = date(2026, 12, 23)


@pytest.mark.parametrize(
    ("texto", "centavos"),
    [
        ("1.234,56", 123_456), ("1234,5", 123_450), ("12.50", 1_250), ("1.234", 123_400),
        ("R$ 10", 1_000), ("0,01", 1), ("1.000.000,00", 100_000_000), ("0,10", 10),
    ],
)  # fmt: skip
def test_le_reais(texto, centavos):
    assert ler_reais(texto) == centavos


@pytest.mark.parametrize(
    "texto", ["", "abc", "1,234.56", "1.23.4", "1,999", "-5", "1e5", "١٢", "NaN"]
)
def test_recusa_valor_ambiguo_ou_invalido(texto):
    with pytest.raises(ValueError, match="Digite"):
        ler_reais(texto)


def test_escrever_e_ler_sao_inversos():
    for centavos in [*range(0, 3000, 7), 99_999, 100_000, 123_456_789, MAXIMO]:
        assert ler_reais(escrever_reais(centavos)) == centavos
    assert escrever_reais(-123_456) == "-R$ 1.234,56"
    with pytest.raises(ValueError, match="maior"):
        ler_reais("100.000.000,00")


def test_dia_31_volta_depois_de_fevereiro():
    datas = list(ocorrencias(date(2028, 1, 31), "mensal", date(2028, 5, 31)))
    assert [d.day for d in datas] == [31, 29, 31, 30, 31]  # 2028 é bissexto
    assert somar_meses(date(2027, 1, 31), 1) == date(2027, 2, 28)
    assert somar_meses(date(2026, 12, 15), 1) == date(2027, 1, 15)
    assert somar_meses(date(2027, 1, 15), -1) == date(2026, 12, 15)


def test_recorrencias():
    fim = date(2027, 1, 6)
    assert [d.day for d in ocorrencias(DIA, "semanal", fim)] == [23, 30, 6]
    assert len(list(ocorrencias(DIA, "personalizada", fim, dias=10))) == 2
    assert len(list(ocorrencias(date(2024, 2, 29), "anual", date(2027, 3, 1)))) == 4
    assert [d.day for d in ocorrencias(DIA, "semanal", fim, depois_de=DIA)] == [30, 6]
    with pytest.raises(ValueError, match="inválida"):
        list(ocorrencias(DIA, "personalizada", fim))


@pytest.mark.parametrize(
    ("pago", "vencimento", "extra", "esperado"),
    [
        (0, DIA, {}, "pendente"),
        (12_000, DIA, {}, "parcial"),
        (20_000, date(2026, 1, 1), {}, "paga"),
        (0, date(2026, 12, 22), {}, "atrasada"),
        (12_000, date(2026, 12, 22), {}, "atrasada"),
        (17_500, date(2026, 12, 22), {"quitada": True}, "paga"),
        (20_000, DIA, {"cancelada": True}, "cancelada"),
    ],
)
def test_situacao_da_despesa(pago, vencimento, extra, esperado):
    opcoes = {"quitada": False, "cancelada": False} | extra
    assert c.situacao_despesa(20_000, pago, vencimento, DIA, **opcoes) == esperado


def test_regra_b_economia_so_com_quitacao():
    assert c.diferenca(20_000, 12_000, fechada=False) == 0
    assert c.restante(20_000, 12_000, fechada=False) == 8_000
    assert c.diferenca(20_000, 17_500, fechada=True) == 2_500
    assert c.restante(20_000, 17_500, fechada=True) == 0
    assert c.diferenca(20_000, 23_000, fechada=False) == -3_000


def test_saldo_ignora_movimento_anterior_a_data_inicial():
    movimentos = [(date(2026, 12, 22), 99_999), (DIA, 250_000), (DIA, -20_000)]
    assert c.saldo(50_000, DIA, movimentos) == 280_000


def test_exemplo_do_dinheiro_livre_no_planejamento():
    livre = c.DinheiroLivre(
        saldo=280_000, a_vencer=35_000, faturas=45_000, orcamento_essencial=40_000, reservado=70_000
    )
    assert livre.total == 90_000


def test_horizonte():
    assert c.horizonte(DIA, [date(2027, 1, 5), date(2026, 12, 30)]) == (date(2026, 12, 30), True)
    # Previsto para hoje ou atrasado não serve de garantia.
    assert c.horizonte(DIA, [DIA, date(2026, 12, 1)]) == (date(2027, 1, 22), False)


def test_regra_f_valores_exatos():
    estouro = c.orientar(-10_000, 5_000)
    assert (estouro.estourou, estouro.falta_para_fechar, estouro.falta_para_meta) == (
        True, 10_000, 15_000,
    )  # fmt: skip
    assert c.orientar(0, 5_000).estourou is False
    assert c.orientar(3_000, 5_000).falta_para_meta == 2_000
    assert c.orientar(8_000, 5_000) == c.Orientacao(8_000, 0, 0)


def test_renda_conservadora():
    assert c.renda_de_referencia([250_000, 250_000]) is None
    assert c.renda_de_referencia([200_000, 250_000, 900_000]) == 250_000
    assert c.renda_de_referencia([0, 300_000, 300_000]) == 200_000
    assert c.renda_de_referencia([999_999, *[100_000] * 6]) == 100_000
