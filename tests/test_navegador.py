"""Percurso da conta no Microsoft Edge."""

import pytest
from playwright.sync_api import expect

from tests.conftest import SENHA
from tests.navegador import comecar, conferir, criar_conta

pytestmark = [pytest.mark.navegador, pytest.mark.usefixtures("banco_real")]


def test_percurso_completo_com_acessibilidade_em_todas_as_telas(pagina):
    pagina.goto("/")
    conferir(pagina, "cadastrar")
    codigos = criar_conta(pagina)
    assert len(codigos) == 8
    conferir(pagina, "codigos")
    pagina.get_by_role("link", name="Já guardei os códigos").click()
    conferir(pagina, "saldo")
    pagina.get_by_label("Quanto dinheiro você tem").fill("500")
    pagina.get_by_role("button", name="Gravar").click()
    conferir(pagina, "inicio-vazio")
    pagina.get_by_text("Mais", exact=True).click()
    pagina.get_by_role("link", name="Segurança", exact=True).click()
    conferir(pagina, "seguranca")
    pagina.get_by_text("Mais", exact=True).click()
    pagina.get_by_role("button", name="Sair").click()
    conferir(pagina, "entrar")

    pagina.get_by_role("link", name="Esqueci a senha").click()
    conferir(pagina, "recuperar")
    nova = "outra frase bem comprida 91"
    pagina.get_by_label("E-mail").fill("ana@exemplo.test")
    pagina.get_by_label("Código de recuperação").fill(codigos[0])
    pagina.get_by_label("Nova senha", exact=True).fill(nova)
    pagina.get_by_label("Repita a nova senha").fill(nova)
    pagina.get_by_role("button", name="Trocar senha").click()
    expect(pagina.get_by_text("Senha alterada. Entre com a nova senha.")).to_be_visible()
    pagina.get_by_label("E-mail").fill("ana@exemplo.test")
    pagina.get_by_label("Senha", exact=True).fill(nova)
    pagina.keyboard.press("Enter")
    expect(pagina.get_by_role("heading", name="Olá, Ana")).to_be_visible()

    for caminho in ("privacidade", "termos"):
        pagina.goto(f"/{caminho}/")
        conferir(pagina, caminho)


def test_erro_recebe_foco_e_o_que_foi_digitado_permanece(pagina):
    pagina.goto("/")
    pagina.get_by_label("Como quer ser chamado").fill("Ana")
    pagina.get_by_label("E-mail").fill("ana@exemplo.test")
    pagina.get_by_label("Senha", exact=True).fill("curta")
    pagina.get_by_label("Repita a senha").fill("curta")
    pagina.get_by_role("button", name="Criar conta").click()
    campo = pagina.get_by_label("Senha", exact=True)
    expect(campo).to_be_focused()
    expect(campo).to_have_attribute("aria-invalid", "true")
    expect(pagina.get_by_label("E-mail")).to_have_value("ana@exemplo.test")
    conferir(pagina, "cadastrar-erro")


def test_teclado_e_links(pagina):
    comecar(pagina)
    pagina.goto("/")
    pagina.keyboard.press("Tab")
    expect(pagina.get_by_role("link", name="Ir para o conteúdo")).to_be_focused()
    pagina.keyboard.press("Enter")
    expect(pagina.locator("main")).to_be_focused()
    for caminho in (
        "/",
        "/despesas/",
        "/receitas/",
        "/recorrencias/",
        "/cartoes/",
        "/cartoes/compras/",
        "/categorias/",
        "/saldo/",
        "/conta/seguranca/",
        "/privacidade/",
        "/termos/",
    ):
        pagina.goto(caminho)
        for url in {a.get_attribute("href") for a in pagina.get_by_role("link").all()}:
            if not url.startswith("#"):
                assert pagina.request.get(url).status == 200, url


def test_encerrar_outro_acesso(pagina, edge, endereco):
    comecar(pagina)
    outro = edge.new_context(base_url=endereco)
    aba = outro.new_page()
    aba.goto("/conta/entrar/")
    aba.get_by_label("E-mail").fill("ana@exemplo.test")
    aba.get_by_label("Senha", exact=True).fill(SENHA)
    aba.get_by_role("button", name="Entrar").click()
    expect(aba.get_by_role("heading", name="Olá, Ana")).to_be_visible()

    pagina.goto("/conta/seguranca/")
    pagina.get_by_role("button", name="Encerrar").click()
    expect(pagina.get_by_text("Acesso encerrado.", exact=True)).to_be_visible()
    aba.reload()
    expect(aba.get_by_role("heading", name="Entrar")).to_be_visible()
    outro.close()
