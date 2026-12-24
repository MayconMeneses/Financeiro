"""Percurso financeiro no Microsoft Edge: cenários 1, 2 e 7 e o aviso de estouro."""

import pytest
from playwright.sync_api import expect

from tests.navegador import comecar, conferir

pytestmark = [pytest.mark.navegador, pytest.mark.usefixtures("banco_real")]
VERMELHO = "rgb(163, 36, 24)"


def nova_despesa(aba, descricao, valor, categoria="Energia"):
    aba.goto("/despesas/nova/")
    aba.get_by_label("Descrição").fill(descricao)
    aba.get_by_label("Valor", exact=True).fill(valor)
    aba.get_by_label("Categoria").select_option(label=categoria)
    aba.get_by_role("button", name="Salvar").click()
    expect(aba.get_by_role("heading", name=descricao)).to_be_visible()


def test_receber_pagar_em_parte_e_quitar(pagina, tmp_path):
    comecar(pagina)
    pagina.get_by_role("link", name="Adicionar receita").click()
    conferir(pagina, "receita-nova")
    pagina.get_by_label("Descrição").fill("Trabalho")
    pagina.get_by_label("Valor", exact=True).fill("2.500,00")
    pagina.get_by_label("Categoria").select_option(label="Trabalho extra")
    pagina.get_by_label("Já recebi este valor").check()
    pagina.get_by_role("button", name="Salvar").click()
    expect(pagina.get_by_text("Receita recebida.")).to_be_visible()
    conferir(pagina, "receita")
    pagina.goto("/")
    expect(pagina.locator(".livre .numero")).to_have_text(
        "R$ 1.500,00"
    )  # metade é planejada para guardar

    nova_despesa(pagina, "Conta de luz", "200")
    pagina.get_by_role("link", name="Registrar pagamento").click()
    conferir(pagina, "pagar")
    pagina.get_by_label("Valor pago").fill("120")
    pagina.get_by_role("button", name="Registrar pagamento").click()
    expect(pagina.get_by_text("Escolha uma das duas opções.")).to_be_visible()
    conferir(pagina, "pagar-pergunta")
    pagina.get_by_label("Ainda falta pagar o restante").check()
    pagina.get_by_role("button", name="Registrar pagamento").click()
    expect(pagina.locator(".conta .total")).to_contain_text("R$ 80,00")
    (recibo := tmp_path / "recibo.pdf").write_bytes(b"%PDF-" + b"0" * 9_000_000)
    pagina.get_by_label("Arquivo").set_input_files(recibo)
    assert pagina.get_by_label("Arquivo").evaluate("e => e.checkValidity()")
    pagina.get_by_role("button", name="Anexar comprovante").click()
    expect(pagina.get_by_role("link", name="recibo.pdf", exact=True)).to_be_visible()
    conferir(pagina, "despesa")
    (grande := tmp_path / "grande.pdf").write_bytes(b"%PDF-" + b"0" * 10**7 * 2)
    pagina.get_by_label("Arquivo").set_input_files(grande)
    assert not pagina.get_by_label("Arquivo").evaluate("e => e.checkValidity()")

    pagina.get_by_role("link", name="Registrar pagamento").click()
    pagina.get_by_label("Valor pago").fill("55")
    pagina.get_by_label("A conta foi quitada por este valor").check()
    pagina.get_by_role("button", name="Registrar pagamento").click()
    expect(pagina.locator(".economia")).to_contain_text("R$ 25,00")
    pagina.goto("/")
    expect(pagina.locator(".livre .numero")).to_have_text("R$ 1.325,00")

    pagina.goto("/despesas/")
    conferir(pagina, "despesas")
    pagina.get_by_role("link", name="Conta de luz").click()
    pagina.get_by_role("link", name="Estornar").first.click()
    conferir(pagina, "confirmar")
    pagina.get_by_role("button", name="Estornar pagamento").click()
    expect(pagina.get_by_text("Pagamento estornado.")).to_be_visible()
    pagina.goto("/")
    expect(pagina.locator(".livre .numero")).not_to_have_text("R$ 1.325,00")


def test_estouro_fica_vermelho_com_valor_exato(pagina):
    comecar(pagina)
    nova_despesa(pagina, "Conserto", "580", "Manutenção e consertos")
    pagina.goto("/")
    aviso = pagina.locator(".livre")
    expect(aviso).to_contain_text("R$ 80,00 acima do limite")
    expect(aviso).to_contain_text("são R$ 130,00")
    expect(aviso).to_have_css("background-color", VERMELHO)
    pagina.get_by_text("Como chegamos a esse valor").click()
    conferir(pagina, "inicio-estourou")


def test_recorrencia_categoria_menu_e_sugestao(pagina):
    comecar(pagina)
    pagina.goto("/recorrencias/nova/")
    conferir(pagina, "recorrencia-nova")
    pagina.get_by_label("Descrição").fill("Academia")
    pagina.get_by_label("Valor de cada conta").fill("99,90")
    pagina.get_by_label("Categoria").select_option(label="Academia")
    pagina.get_by_role("button", name="Salvar").click()
    expect(pagina.get_by_text("Recorrência criada.")).to_be_visible()
    conferir(pagina, "recorrencias")

    pagina.goto("/despesas/nova/")
    pagina.get_by_label("Descrição").fill("academia")
    pagina.get_by_label("Descrição").press("Tab")
    expect(pagina.get_by_label("Categoria").locator("option:checked")).to_have_text("Academia")
    pagina.get_by_role("button", name="Salvar").click()  # falta o valor
    expect(pagina.get_by_label("Valor", exact=True)).to_be_focused()
    conferir(pagina, "despesa-erro")

    pagina.get_by_text("Mais", exact=True).click()
    conferir(pagina, "menu-aberto")
    pagina.keyboard.press("Escape")
    expect(pagina.get_by_role("link", name="Categorias")).to_be_hidden()
    pagina.goto("/categorias/")
    conferir(pagina, "categorias")
    pagina.get_by_label("Nome").fill("Cinema")
    pagina.get_by_label("Dentro de").select_option(label="Lazer")
    pagina.get_by_role("button", name="Criar categoria").click()
    expect(pagina.get_by_role("link", name="Lazer › Cinema")).to_be_visible()
