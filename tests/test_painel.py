"""Tela inicial: mesmos números dos relatórios, e vermelho quando passa do limite."""

from datetime import date

import pytest

from apps.graficos.barras import Barra, barras
from apps.graficos.base import BASE, TOPO, Escala, curto, teto
from apps.graficos.colunas import Serie, colunas
from apps.graficos.linha import linha
from tests.apoio import (
    categoria,
    guardar,
    investir,
    nova_compra,
    nova_despesa,
    nova_receita,
    objetivo,
    orcar,
    pagar,
    receber,
    reserva,
    saldo,
)

MESES = ["nov/2026", "dez/2026"]


def test_escala_sempre_mostra_o_zero_e_cabe_no_desenho():
    for valores in ([0], [1], [-1], [123_456], [-50_000, 80_000], [9_999_999_999]):
        escala = Escala.para(valores)
        assert all(TOPO <= escala.y(v) <= BASE for v in [0, *valores])
    assert [teto(v) for v in (1_001, 2_100, 3_000, 5_001)] == [2_000, 2_500, 5_000, 10_000]
    assert [curto(v) for v in (99_900, 150_000, -200_000, 123_456_700)] == [
        "R$ 999", "R$ 1,5 mil", "-R$ 2 mil", "R$ 1,2 mi",
    ]  # fmt: skip


def test_coluna_fica_vermelha_so_no_que_passou():
    g = colunas(
        "T", MESES,
        [Serie("Recebido", [100, 100]), Serie("Gastos", [90, 150], "serie-2", [100, 100], "Acima")],
    )  # fmt: skip
    classes = [[p["classe"] for p in grupo["partes"]] for grupo in g.dados["grupos"]]
    assert classes == [["serie-1", "serie-2"], ["serie-1", "serie-2", "estouro"]]
    assert ("estouro", "Acima") in g.legenda
    assert g.linhas[1] == ["dez/2026", "R$ 1,00", "R$ 1,50"]
    assert all(isinstance(p["altura"], int) for grupo in g.dados["grupos"] for p in grupo["partes"])


def test_barra_e_linha_avisam_por_escrito():
    dentro, fora = barras("T", [Barra("A", 50, 100), Barra("B", 150, 100)]).dados["itens"]
    assert (dentro["fora"], dentro["passou"]) == (0, "")
    assert fora["fora"] > 0
    assert fora["passou"] == "R$ 0,50 acima do limite"
    sem_limite = barras("T", [Barra("A", 1, 0)]).dados["itens"][0]
    assert sem_limite["fora"] > 0  # orçamento zero também estoura
    g = linha("T", MESES, [100, -5], "Saldo")
    assert [p["negativo"] for p in g.dados["pontos"]] == [False, True]
    assert g.legenda == [("estouro", "Abaixo de zero")]


@pytest.mark.django_db
def test_painel_mostra_os_mesmos_numeros_dos_relatorios(cliente_ana, ana, relogio):
    orcar(ana, categoria(ana).nome, 5_000)
    pagar(ana, nova_despesa(ana, 12_000), 9_000)
    luz = nova_despesa(ana, 8_000, descricao="Luz")
    pagar(ana, luz, 7_000, quitar=True)
    nova_compra(ana, 30_000, 3)
    receber(ana, nova_receita(ana, 10_000), 10_000)
    nova_receita(ana, 80_000, date(2026, 12, 30), descricao="Extra")
    guardar(ana, reserva(ana), 2_000)
    investir(ana, 1_000, cofre=objetivo(ana))
    pagina = cliente_ana.get("/")
    painel = pagina.context

    def total(nome, n=-1, consulta=""):
        r = cliente_ana.get(f"/relatorios/{nome}/{consulta}")
        return r.context["totais"][-1]["celulas"][n]["texto"]

    texto = pagina.content.decode()
    assert painel["gasto_no_mes"] == 12_000 + 7_000 + 10_000
    assert total("despesas") == "R$ 290,00"
    assert "R$ 290,00" in texto
    assert (painel["em_cartoes"], total("faturas", consulta="?ate=2027-12")) == (
        30_000,
        "R$ 300,00",
    )
    assert painel["livre"].saldo == saldo(ana)
    assert (painel["reserva_total"], painel["objetivos_total"]) == (2_000, 1_000)
    assert total("objetivos", 3) == "R$ 30,00"
    assert (painel["economia_no_mes"], total("economia")) == (1_000, "R$ 10,00")
    assert painel["proximo_recebimento"].descricao == "Extra"
    assert [i.linha.excesso for i in painel["estourados"]] == [24_000]
    assert "R$ 240,00 acima do limite" in texto
    assert 'class="estouro"' in texto
    assert "Os gastos do mês passaram do que você recebeu." in texto
    assert len(painel["graficos"]) == 2
    assert len(painel["mais_graficos"]) == 4


@pytest.mark.django_db
def test_painel_vazio_e_sem_saldo_informado_abre(cliente_ana):
    texto = cliente_ana.get("/").content.decode()
    assert "Os gastos do mês passaram" not in texto
    assert "estouro" not in texto


@pytest.mark.django_db
def test_consultas_do_painel_nao_crescem_com_os_lancamentos(cliente_ana, ana):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    def contar():
        with CaptureQueriesContext(
            connection,
        ) as c:
            assert cliente_ana.get("/").status_code == 200
        return len(c)

    def lancar():
        nova_despesa(ana)
        nova_compra(ana, 3_000, 3)
        receber(ana, nova_receita(ana), 100)

    lancar()
    contar()
    poucas = contar()
    for _ in range(8):
        lancar()
    contar()
    assert contar() <= poucas + 2, poucas
    assert poucas < 130, poucas


@pytest.mark.parametrize("meses", [1, 6, 12, 24])
def test_colunas_nao_cobrem_os_valores_do_eixo(meses):
    """O maior texto do eixo, "R$ 12,5 mil", ocupa até 60 unidades do desenho."""
    series = [Serie("Recebido", [2_500_000] * meses), Serie("Gastos", [900_000] * meses)]
    dados = colunas("Teste", ["jan/2026"] * meses, series).dados
    assert "R$ 12,5 mil" in [g["texto"] for g in dados["guias"]]
    partes = [p for g in dados["grupos"] for p in g["partes"]]
    assert min(p["x"] for p in partes) >= 60
    assert max(p["x"] + p["largura"] for p in partes) <= 276
