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


def test_nova_senha_pelo_link_do_email(banco_real, pagina, endereco, settings, recusas_esperadas):
    from django.contrib.auth.tokens import default_token_generator

    from apps.contas.models import Usuario

    settings.EMAIL_LIGADO = True
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.DEFAULT_FROM_EMAIL = "nao-responda@exemplo.test"
    recusas_esperadas.append("404")
    comecar(pagina)
    pagina.context.clear_cookies()
    pagina.goto("/conta/entrar/")
    pagina.get_by_role("link", name="Esqueci a senha").click()
    conferir(pagina, "pedir-link")
    pagina.get_by_label("E-mail").fill("ana@exemplo.test")
    pagina.get_by_role("button", name="Enviar link").click()
    expect(pagina.get_by_role("heading", name="Confira seu e-mail")).to_be_visible()
    conferir(pagina, "link-enviado")

    ana = Usuario.objects.get()
    link = f"/conta/recuperar/{ana.pk}/{default_token_generator.make_token(ana)}/"
    pagina.goto(link)
    conferir(pagina, "nova-senha")
    pagina.get_by_label("Nova senha", exact=True).fill("outra frase bem comprida 91")
    pagina.get_by_label("Repita a nova senha").fill("outra frase bem comprida 91")
    pagina.get_by_role("button", name="Trocar senha").click()
    expect(pagina.get_by_text("Senha alterada")).to_be_visible()
    pagina.goto(link)
    expect(pagina.get_by_role("heading", name="Este link não vale mais")).to_be_visible()
    conferir(pagina, "link-vencido")
