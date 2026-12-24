from datetime import date

import pytest

from apps.dominio.datas import dia_sem_expediente
from apps.dominio.guardar import falta_guardar, planejar
from apps.dominio.orcamento import Gasto, Linha, Versao, minha_parte, remanejar, vigente
from apps.dominio.reservas import conclusao, distribuir, media_essencial, por_mes

JAN, FEV, MAR = (date(2027, m, 1) for m in (1, 2, 3))


@pytest.mark.parametrize(
    ("plano", "sobra", "esperado"),
    [
        (0, 40_000, 20_000),  # metade da sobra
        (20_000, 25_000, 20_000),  # gastar a parte livre não reduz o plano
        (30_000, 12_000, 12_000),  # cenário 11: estouro de 180 sobre 300
        (30_000, -10_000, 0),  # cenário 11: estouro de 400
        (0, 6_000, 5_000),  # meta mínima acima da metade
        (0, 3_000, 3_000),  # nem a meta cabe
        (20_000, 100_000, 50_000),  # sobe com a sobra
        (0, 0, 0),
    ],
)
def test_plano_de_guardar(plano, sobra, esperado):
    assert planejar(plano, sobra, 5_000, 50) == esperado


@pytest.mark.parametrize(
    ("plano", "sobra", "guardado", "novo", "falta"),
    [
        (20_000, 20_000, 20_000, 20_000, 0),  # guardou tudo: a sobra restante é livre
        (20_000, 30_000, 10_000, 20_000, 10_000),
        (20_000, 90_000, -50_000, 20_000, 20_000),  # retirada antiga não infla o plano
        (20_000, 40_000, -50_000, 20_000, 20_000),  # e gastá-la não muda nada
        (20_000, -5_000, 20_000, 15_000, 0),  # já guardou, e as contas passaram da sobra
    ],
)
def test_guardar_cumpre_o_plano(plano, sobra, guardado, novo, falta):
    assert planejar(plano, sobra, 5_000, 50, guardado) == novo
    assert falta_guardar(novo, guardado) == falta


def test_metas_e_previsao():
    hoje = date(2026, 12, 23)
    assert media_essencial([10, 20]) is None
    assert media_essencial([900, 10, 20, 31, 10, 10, 10]) == 16  # só os seis últimos
    assert por_mes(100_000, hoje, date(2027, 2, 1)) == 33_334
    assert por_mes(100_000, hoje, date(2026, 11, 1)) == 100_000
    assert por_mes(100_000, hoje, None) is None
    assert conclusao(100_000, 30_000, hoje) == date(2027, 4, 1)
    assert conclusao(100_000, 0, hoje) is None


def test_distribuir_segue_a_ordem():
    objetivos = [(2, 3_000, 9_000), (3, 5_000, 5_000)]
    assert distribuir(20_000, 1, 10_000, 40_000, objetivos) == [(1, 12_000), (2, 3_000), (3, 5_000)]
    assert distribuir(4_000, 1, 10_000, 40_000, objetivos) == [(1, 4_000)]
    assert distribuir(20_000, None, 0, 0, objetivos) == [(2, 9_000), (3, 5_000)]
    assert distribuir(0, 1, 1, 1, objetivos) == []


def test_percentuais_extremos():
    assert planejar(0, 40_000, 5_000, 100) == 40_000
    assert planejar(0, 40_000, 5_000, 0) == 5_000


def test_versao_do_orcamento():
    base = [Versao(JAN, 60_000), Versao(FEV, 40_000, so_este_mes=True)]
    assert [vigente(base, m) for m in (JAN, FEV, MAR)] == [60_000, 40_000, 60_000]
    assert vigente(base, date(2026, 12, 1)) is None
    assert vigente([*base, Versao(FEV, 50_000)], MAR) == 50_000
    assert vigente([*base, Versao(MAR, None)], MAR) is None
    # Definir janeiro depois de fevereiro não muda o que já vale para março.
    assert vigente([Versao(FEV, 9), Versao(JAN, 5)], MAR) == 9


def test_parte_do_usuario_e_economia():
    assert minha_parte(0, 20_000, 8_000) == Gasto(0, 12_000, 0)
    assert minha_parte(20_000, 0, 8_000) == Gasto(12_000, 0, 0)
    quitada = Linha(20_000, minha_parte(17_500, 0, 0, economia=2_500))
    assert (quitada.restante, quitada.a_reservar) == (2_500, 0)
    acima = Linha(10_000, Gasto(18_000))
    assert (acima.excesso, acima.restante, acima.percentual) == (8_000, 0, 180)


def test_remanejar_tira_das_maiores_folgas():
    assert remanejar(8_000, [(1, 3_000), (2, 6_000), (3, 0)]) == [(2, 6_000), (1, 2_000)]
    assert remanejar(8_000, [(1, 3_000)]) == [(1, 3_000)]
    assert remanejar(0, [(1, 3_000)]) == []


def test_dias_sem_expediente():
    assert dia_sem_expediente(date(2027, 3, 26)) == "feriado nacional"  # Sexta-feira Santa
    assert dia_sem_expediente(date(2026, 12, 25)) == "feriado nacional"
    assert dia_sem_expediente(date(2026, 12, 26)) == "sábado"
    assert dia_sem_expediente(date(2026, 12, 23)) == ""
