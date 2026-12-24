"""Convite do começo ao fim: duas pessoas no mesmo sistema, cada uma com os seus dados."""

import pytest
from playwright.sync_api import expect

from tests.conftest import SENHA
from tests.navegador import comecar, conferir

pytestmark = pytest.mark.navegador


def test_duas_pessoas_no_mesmo_sistema(banco_real, pagina, endereco):
    comecar(pagina, "1.234,00")
    pagina.goto("/conta/convites/")
    pagina.get_by_label("Para quem é").fill("Caio, cliente de teste")
    pagina.get_by_role("button", name="Criar convite").click()
    expect(pagina.get_by_role("heading", name="Convite criado")).to_be_visible()
    conferir(pagina, "convites")
    codigo = pagina.locator("code").inner_text()

    outro = pagina.context.browser.new_context(base_url=endereco, locale="pt-BR")
    aba = outro.new_page()
    aba.goto("/conta/entrar/")
    aba.get_by_role("link", name="Recebi um convite").click()
    conferir(aba, "cadastro-convite")
    aba.get_by_label("Como quer ser chamado").fill("Caio")
    aba.get_by_label("E-mail").fill("caio@exemplo.test")
    aba.get_by_label("Senha", exact=True).fill(SENHA)
    aba.get_by_label("Repita a senha").fill(SENHA)
    aba.get_by_label("Código do convite").fill(codigo)
    aba.get_by_role("button", name="Criar conta").click()
    aba.get_by_role("link", name="Já guardei os códigos").click()
    aba.get_by_label("Quanto dinheiro você tem").fill("77,00")
    aba.get_by_role("button", name="Gravar").click()
    expect(aba.get_by_role("heading", name="Olá, Caio")).to_be_visible()
    expect(aba.locator("main")).to_contain_text("77,00")
    expect(aba.locator("main")).not_to_contain_text("1.234,00")
    assert aba.locator("nav a[href='/copias/'], nav a[href='/conta/convites/']").count() == 0

    pagina.goto("/conta/convites/")
    conferir(pagina, "contas")
    pagina.get_by_role("button", name="Bloquear a conta de Caio").click()
    expect(pagina.locator("main")).to_contain_text("Bloqueada")
    conferir(pagina, "conta-bloqueada")
    aba.goto("/")
    expect(aba.get_by_label("Senha", exact=True)).to_be_visible()
    outro.close()

    pagina.goto("/")
    expect(pagina.locator("main")).to_contain_text("1.234,00")
    pagina.goto("/conta/dados/")
    expect(pagina.locator("main")).to_contain_text("a sua não pode ser excluída")
    conferir(pagina, "dados-com-outras-contas")
