"""Percurso dos cartões no Microsoft Edge: cenários 3 a 6."""

import pytest
from playwright.sync_api import expect

from tests.navegador import comecar, conferir

pytestmark = [pytest.mark.navegador, pytest.mark.usefixtures("banco_real")]


def cartoes(aba):
    aba.get_by_role("link", name="Cartões", exact=True).click()
    aba.get_by_role("button", name="Cadastrar Inter e Nubank").click()
    expect(aba.get_by_role("link", name="Nubank", exact=True)).to_be_visible()


def test_compra_fatura_e_pagamento(pagina):
    comecar(pagina, "2.800,00")
    pagina.goto("/cartoes/")
    conferir(pagina, "cartoes-vazio")
    cartoes(pagina)
    pagina.get_by_role("link", name="Nova compra").click()
    conferir(pagina, "compra-nova")
    pagina.get_by_label("Descrição").fill("Supermercado")
    pagina.get_by_label("Valor total").fill("300")
    pagina.get_by_label("Cartão").select_option(label="Nubank")
    pagina.get_by_label("Categoria").select_option(label="Alimentação")
    pagina.get_by_role("button", name="Salvar").click()
    expect(pagina.locator(".conta .total")).to_contain_text("R$ 300,00")
    pagina.goto("/")
    expect(pagina.locator(".numeros dd").first).to_have_text("R$ 2.800,00")
    # Sobra de 2.500 menos os 1.400 planejados quando a sobra era de 2.800.
    expect(pagina.locator(".livre .numero")).to_have_text("R$ 1.100,00")
    conferir(pagina, "inicio-com-fatura")

    pagina.get_by_role("link", name="Nubank", exact=True).click()
    pagina.get_by_role("link", name="Registrar pagamento").click()
    conferir(pagina, "fatura-pagar")
    pagina.get_by_role("button", name="Registrar pagamento").click()
    expect(pagina.locator(".conta .total")).to_contain_text("R$ 0,00")
    conferir(pagina, "fatura")
    pagina.goto("/")
    expect(pagina.locator(".numeros dd").first).to_have_text("R$ 2.500,00")
    pagina.goto("/cartoes/")
    conferir(pagina, "cartoes")
    pagina.get_by_role("link", name="Nubank", exact=True).click()
    conferir(pagina, "cartao")


def test_parcelamento_existente_e_antecipacao(pagina):
    comecar(pagina, "1.000,00")
    cartoes(pagina)
    pagina.get_by_role("link", name="Parcelamentos existentes").click()
    pagina.get_by_role("link", name="Adicionar parcelamento").click()
    conferir(pagina, "parcelamento-novo")
    pagina.get_by_label("Nome da compra").fill("Eletrodoméstico")
    pagina.get_by_label("Cartão").select_option(label="Nubank")
    pagina.get_by_label("Categoria").select_option(label="Compras domésticas")
    pagina.get_by_label("Valor original da compra").fill("1.200,00")
    pagina.get_by_label("Total de parcelas").fill("12")
    pagina.get_by_label("Parcelas já pagas").fill("4")
    pagina.get_by_label("Valor de cada parcela").fill("100")
    pagina.get_by_label("Fatura da próxima parcela").select_option(index=4)
    pagina.get_by_role("button", name="Salvar").click()
    expect(pagina.locator(".conta .total")).to_contain_text("R$ 800,00")
    conferir(pagina, "compra-parcelada")
    pagina.goto("/cartoes/parcelamentos/")
    expect(pagina.get_by_text("4 pagas, 8 restantes")).to_be_visible()
    conferir(pagina, "parcelamentos")

    pagina.get_by_role("link", name="Eletrodoméstico").click()
    pagina.get_by_role("link", name="Simular antecipação").click()
    conferir(pagina, "antecipar")
    pagina.get_by_label("Valor para antecipar essas parcelas").fill("730")
    pagina.get_by_label("O informado pelo banco").check()
    pagina.get_by_label("Pago na hora").check()
    pagina.get_by_role("button", name="Simular").click()
    expect(pagina.locator(".economia")).to_contain_text("R$ 70,00")
    conferir(pagina, "antecipar-resultado")
    pagina.get_by_label("Já antecipei essas parcelas").check()
    pagina.get_by_role("button", name="Registrar antecipação").click()
    expect(pagina.get_by_text("Antecipação registrada.")).to_be_visible()
    expect(pagina.locator(".conta .total")).to_contain_text("R$ 0,00")
    pagina.goto("/")
    expect(pagina.locator(".numeros dd").first).to_have_text("R$ 270,00")
