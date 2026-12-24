"""Percurso no Microsoft Edge: painel, gráficos, relatórios e arquivos."""

from datetime import timedelta

import pytest
from playwright.sync_api import expect

from apps.caixa.servicos import configurar
from apps.contas.models import Usuario
from apps.nucleo.tempo import hoje
from apps.relatorios.catalogo import RELATORIOS
from tests.apoio import (
    IP,
    categoria,
    dividir,
    guardar,
    investir,
    nova_compra,
    nova_receita,
    objetivo,
    orcar,
    pagar,
    receber,
    reserva,
)
from tests.apoio import nova_despesa as lancar
from tests.navegador import comecar, conferir

pytestmark = [pytest.mark.navegador, pytest.mark.usefixtures("banco_real")]


def _preencher(ana) -> None:
    """Meses com sobra e com estouro, para os gráficos terem o que mostrar."""
    dados = {
        "saldo_inicial": 50_000, "data_inicial": hoje() - timedelta(days=170),
        "renda_referencia": 250_000, "meta_guardar": 5_000, "percentual_guardar": 50,
    }  # fmt: skip
    configurar(ana, dados, IP)
    orcar(ana, "Alimentação", 60_000)
    orcar(ana, "Lazer", 40_000)
    for n, (ganho, mercado, lazer) in enumerate(
        [(250, 60, 20), (240, 90, 25), (180, 160, 60), (260, 80, 10), (210, 70, 30)], 1
    ):
        dia = hoje() - timedelta(days=30 * n)
        receber(ana, nova_receita(ana, ganho * 1_000, dia), ganho * 1_000, data=dia)
        for nome, valor in (("Alimentação", mercado), ("Lazer", lazer), ("Moradia", 80)):
            conta = lancar(
                ana, valor * 1_000, dia, descricao=nome, categoria=categoria(ana, nome=nome)
            )
            pagar(ana, conta, valor * 1_000, data=dia)
    guardar(ana, reserva(ana), 20_000)
    investir(ana, 10_000, cofre=objetivo(ana))
    feira = lancar(ana, 95_000, categoria=categoria(ana, nome="Alimentação"), descricao="Feira")
    pagar(ana, feira, 95_000)
    dividir(ana, feira, 5_000)
    nova_compra(ana, 120_000, 4, categoria=categoria(ana, nome="Lazer"), descricao="Televisão")
    lancar(ana, 420_000, hoje() + timedelta(days=5), categoria=categoria(ana, nome="Moradia"))
    nova_receita(ana, 90_000, hoje() + timedelta(days=9))


def test_painel_relatorios_e_arquivos(pagina):
    comecar(pagina)
    conferir(pagina, "painel-vazio")
    _preencher(Usuario.objects.get())
    pagina.goto("/")
    conferir(pagina, "painel")
    pagina.get_by_text("Mais gráficos:").click()
    conferir(pagina, "painel-todos-os-graficos")
    expect(pagina.get_by_text("R$ 300,00 acima do limite").first).to_be_visible()
    pagina.get_by_text("Mais", exact=True).click()
    pagina.get_by_role("link", name="Relatórios", exact=True).click()
    conferir(pagina, "relatorios")
    for nome in RELATORIOS:
        pagina.goto(f"/relatorios/{nome}/")
        conferir(pagina, f"relatorio-{nome}")
        for largura in (320, 375, 1024, 1920):
            pagina.set_viewport_size({"width": largura, "height": 800})
            sobra = pagina.evaluate(
                "(t => t ? t.scrollWidth - t.clientWidth : 0)(document.querySelector('.tabela'))"
            )
            assert sobra <= 0, f"{nome} corta valores em {largura}px"

    pagina.goto("/relatorios/despesas/")
    pagina.get_by_label("Forma de pagamento").select_option("credito")
    pagina.get_by_role("button", name="Filtrar").click()
    expect(pagina.locator("tbody tr")).to_have_count(1)
    for formato, extensao in (("PDF", "pdf"), ("Excel", "xlsx"), ("CSV", "csv")):
        with pagina.expect_download() as baixado:
            pagina.get_by_role("link", name=f"Baixar {formato}").click()
        assert baixado.value.suggested_filename == f"despesas-{hoje():%Y-%m-%d}.{extensao}"
    with open(baixado.value.path(), encoding="utf-8-sig") as arquivo:
        assert len(arquivo.read().splitlines()) == 3  # cabeçalho, a compra e o total
