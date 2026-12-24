"""Planejamento no Microsoft Edge: cenários 8, 10 e 11."""

import pytest
from playwright.sync_api import expect

from tests.navegador import comecar, conferir
from tests.test_navegador_financas import nova_despesa

pytestmark = [pytest.mark.navegador, pytest.mark.usefixtures("banco_real")]


def test_dividir_e_receber(pagina):
    comecar(pagina)
    pagina.get_by_text("Mais", exact=True).click()
    pagina.get_by_role("link", name="Família").click()
    conferir(pagina, "familia-vazia")
    pagina.get_by_role("link", name="Nova pessoa").click()
    pagina.get_by_label("Nome ou apelido").fill("João")
    pagina.get_by_role("button", name="Salvar").click()
    nova_despesa(pagina, "Conta de luz", "200")
    pagina.get_by_role("link", name="Dividir com alguém").click()
    pagina.get_by_label("Pessoa", exact=True).select_option(label="João")
    pagina.get_by_label("Parte dessa pessoa").fill("80")
    conferir(pagina, "dividir")
    pagina.get_by_role("button", name="Gravar divisão").click()
    expect(pagina.get_by_text("R$ 80,00 a receber")).to_be_visible()
    conferir(pagina, "despesa-dividida")
    pagina.get_by_role("link", name="João: R$ 80,00").click()
    pagina.get_by_role("link", name="Registrar reembolso").click()
    pagina.get_by_role("button", name="Registrar reembolso").click()
    expect(pagina.locator(".conta .total")).to_contain_text("R$ 0,00")
    conferir(pagina, "divisao")
    pagina.goto("/familia/paga-por-outra-pessoa/")
    conferir(pagina, "paga-por")
    pagina.goto("/familia/")
    conferir(pagina, "familia")


def test_valor_grande_nao_quebra_no_celular(pagina):
    comecar(pagina, "1.123.456,78")
    pagina.goto("/planejamento/")
    conferir(pagina, "planejamento-grande")
    for largura in (320, 375):
        pagina.set_viewport_size({"width": largura, "height": 800})
        quebrados = pagina.evaluate(
            "[...document.querySelectorAll('.conta dd')].filter(e => e.offsetHeight > 0)"
            ".filter(e => { const r = document.createRange(); r.selectNodeContents(e);"
            " return new Set([...r.getClientRects()].map(c => Math.round(c.top))).size > 1 })"
            ".map(e => e.innerText)"
        )
        assert not quebrados, (largura, quebrados)


def test_orcamento_insuficiencia_e_plano(pagina):
    comecar(pagina)
    expect(pagina.locator(".livre .numero")).to_have_text("R$ 250,00")
    for categoria, valor in (("Lazer", "100"), ("Academia", "200"), ("Alimentação", "60")):
        pagina.goto("/orcamento/")
        pagina.get_by_role("link", name=f"Definir orçamento de {categoria}").click()
        pagina.get_by_label("Quanto pode gastar por mês").fill(valor)
        pagina.get_by_role("button", name="Gravar orçamento").click()
    nova_despesa(pagina, "Show", "180", "Lazer")
    pagina.goto("/orcamento/")
    expect(pagina.get_by_text("R$ 80,00 acima do limite.")).to_be_visible()
    conferir(pagina, "orcamento")
    pagina.get_by_role("link", name="Ver de onde tirar para Lazer").click()
    conferir(pagina, "remanejar")
    pagina.get_by_role("button", name="Aplicar neste mês").click()
    expect(pagina.get_by_text("acima do limite")).to_have_count(0)
    pagina.get_by_role("link", name="Alterar orçamento de Lazer").click()
    conferir(pagina, "orcamento-definir")

    nova_despesa(pagina, "Aluguel", "400", "Moradia")
    pagina.goto("/")
    expect(pagina.locator(".livre")).to_contain_text("R$ 140,00 acima do limite")
    conferir(pagina, "inicio-etapa5")
    pagina.goto("/planejamento/")
    expect(pagina.get_by_text("Faltam R$ 140,00 para fechar")).to_be_visible()
    conferir(pagina, "planejamento")
    pagina.get_by_role("link", name="Visão do mês").click()
    conferir(pagina, "planejamento-mes")
    pagina.get_by_role("link", name="Valor a guardar").click()
    conferir(pagina, "guardar")
    pagina.get_by_role("link", name="Desfazer último ajuste").click()
    pagina.get_by_role("button", name="Desfazer ajuste").click()
    expect(pagina.get_by_role("link", name="Religar o automático")).to_be_visible()
    pagina.goto("/alertas/")
    conferir(pagina, "alertas")
    pagina.get_by_role("link", name="Configurar").click()
    conferir(pagina, "alertas-configurar")
    pagina.get_by_label("Dinheiro insuficiente").uncheck()
    pagina.get_by_role("button", name="Salvar").click()
    expect(pagina.get_by_text("1 tipo de alerta desligado.")).to_be_visible()
