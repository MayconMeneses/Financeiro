"""O cliente do link de ativação ao pagamento, com o painel central simulado."""

import pytest
from django.utils import timezone
from playwright.sync_api import expect

from apps.central import rotina
from apps.central.models import SituacaoCentral
from tests.central_apoio import nova_chave, pedir_cadastro, resumo
from tests.conftest import SENHA, criar_usuario
from tests.navegador import conferir

pytestmark = pytest.mark.navegador


@pytest.fixture
def recusas_esperadas():
    return ["status of 410"]  # o link já usado


def test_da_ativacao_ao_pagamento(banco_real, pagina, central):
    criar_usuario("Ana")
    chave = nova_chave()
    central.resumos[chave] = resumo()
    codigo = pedir_cadastro(chave=chave).json()["activationToken"]

    pagina.goto(f"/central/ativar/{codigo}/")
    expect(pagina.get_by_role("heading", name="Ative sua conta")).to_be_visible()
    conferir(pagina, "central-ativar")
    pagina.get_by_label("Senha", exact=True).fill(SENHA)
    pagina.get_by_label("Repita a senha").fill(SENHA)
    pagina.get_by_role("button", name="Ativar a conta").click()
    expect(pagina.locator("code").first).to_be_visible()

    def situacao(nome: str, titulo: str, **mudancas):
        central.resumos[chave] = resumo(**mudancas)
        assert rotina.atualizar_todas() == 0
        pagina.goto("/central/")
        expect(pagina.get_by_role("heading", name=titulo)).to_be_visible()
        conferir(pagina, f"central-{nome}")

    situacao("teste", "Teste grátis")
    limite = int(timezone.now().timestamp() * 1000)
    situacao("atraso", "Pagamento vencido", status="past_due", graceEndsAt=limite)
    situacao("suspensa", "Conta suspensa", status="suspended", blocked=True)
    situacao("encerrada", "Uso encerrado", status="ended", blocked=True)
    pagina.goto("/despesas/")
    expect(pagina.get_by_role("heading", name="Uso encerrado")).to_be_visible()

    pagina.get_by_role("button", name="Assinar o mensal").click()
    destino = pagina.get_by_role("link", name="Ir para o Mercado Pago")
    assert destino.get_attribute("href") == central.pagina
    situacao("em-dia", "Em dia", status="active", autoBilling=True)
    SituacaoCentral.objects.all().delete()
    pagina.goto("/central/")
    expect(pagina.get_by_role("heading", name="Buscando a situação")).to_be_visible()

    pagina.goto(f"/central/ativar/{codigo}/")
    expect(pagina.get_by_role("heading", name="Este link não vale mais")).to_be_visible()
    conferir(pagina, "central-link-invalido")
    for url in ("/ajuda/", "/termos/", "/privacidade/"):
        pagina.goto(url)
        expect(pagina.locator("main")).to_contain_text("ssinatura")
        conferir(pagina, f"{url.strip('/')}-com-central")
