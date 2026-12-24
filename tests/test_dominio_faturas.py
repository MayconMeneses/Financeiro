from datetime import date

import pytest

from apps.dominio import faturas as f

DEZ = date(2026, 12, 1)
JAN = date(2027, 1, 1)


@pytest.mark.parametrize(
    ("data", "fecha", "vence", "esperado"),
    [
        (date(2026, 12, 23), 24, 1, (date(2026, 12, 24), date(2027, 1, 1))),  # Inter
        (date(2026, 12, 24), 24, 1, (date(2027, 1, 24), date(2027, 2, 1))),  # dia do fechamento
        (date(2026, 12, 23), 1, 7, (date(2027, 1, 1), date(2027, 1, 7))),  # Nubank
        (date(2027, 1, 1), 1, 7, (date(2027, 2, 1), date(2027, 2, 7))),
        (date(2027, 2, 10), 31, 10, (date(2027, 2, 28), date(2027, 3, 10))),
        (date(2028, 2, 28), 31, 31, (date(2028, 2, 29), date(2028, 3, 31))),  # bissexto
        (date(2027, 2, 28), 31, 10, (date(2027, 3, 31), date(2027, 4, 10))),
    ],
)
def test_ciclo(data, fecha, vence, esperado):
    assert f.datas_da_fatura(f.competencia_da_compra(data, fecha), fecha, vence) == esperado


def test_datas_coerentes_para_todos_os_dias():
    for mes in (date(2027, 2, 1), date(2028, 2, 1), date(2027, 4, 1), DEZ):
        for fecha in range(1, 32):
            for vence in range(1, 32):
                fechamento, vencimento = f.datas_da_fatura(mes, fecha, vence)
                assert fechamento <= vencimento
                assert fechamento.month == mes.month


def test_dividir():
    assert f.dividir(10_000, 3) == [3_334, 3_333, 3_333]
    for total in (1, 99, 10_000, 123_457):
        for vezes in range(1, 49):
            partes = f.dividir(total, vezes)
            assert (sum(partes), len(partes)) == (total, vezes)


def test_credito_atravessa_faturas():
    e = f.encadear([(10_000, 10_000), (-25_000, 0), (10_000, 0), (20_000, 0), (5_000, 1_000)])
    assert [(x.credito, x.restante, x.excedente) for x in e] == [
        (0, 0, 0), (0, 0, 25_000), (25_000, 0, 15_000), (15_000, 5_000, 0), (0, 4_000, 0),
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("hoje", "total", "pago", "situacao"),
    [
        (date(2026, 12, 23), 100, 0, "aberta"),
        (date(2026, 12, 24), 100, 0, "pendente"),
        (date(2027, 1, 1), 100, 40, "parcial"),
        (date(2027, 1, 2), 100, 40, "atrasada"),
        (date(2027, 1, 2), 100, 100, "paga"),
        (date(2027, 1, 2), 0, 0, "fechada"),
    ],
)
def test_situacao(hoje, total, pago, situacao):
    assert situacao == f.situacao_fatura(
        atual=True, fechamento=date(2026, 12, 24), vencimento=JAN, hoje=hoje, total=total,
        pago=pago, restante=total - pago,
    )  # fmt: skip


def test_simulacao():
    base = {"nominal": 80_000, "saldo": 280_000, "livre": 100_000, "essenciais": 0}
    s = f.simular(**base, nominal_na_atual=10_000, valor=73_000, na_hora=True)
    assert (s.economia, s.saldo_depois, s.livre_depois) == (7_000, 207_000, 37_000)
    s = f.simular(**base, nominal_na_atual=0, valor=85_000, na_hora=False)
    assert (s.economia, s.custo_extra, s.saldo_depois) == (-5_000, 5_000, 280_000)
    s = f.simular(
        nominal=9, nominal_na_atual=0, valor=50, na_hora=True, saldo=60, livre=20, essenciais=30
    )
    assert (s.falta_no_livre, s.falta_nas_essenciais) == (30, 20)
