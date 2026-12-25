"""O cliente do teste grátis ao pagamento, nas telas de verdade e com o pagamento simulado."""

from datetime import timedelta

import pytest
from playwright.sync_api import expect

from apps.assinaturas.models import Assinatura
from apps.contas.models import Usuario
from apps.nucleo.tempo import hoje
from tests.conftest import SENHA, criar_usuario
from tests.navegador import conferir

pytestmark = pytest.mark.navegador


def test_do_teste_gratis_ao_pagamento(banco_real, pagina, mp):
    criar_usuario("Ana")
    bruno = criar_usuario("Bruno")
    pagina.goto("/conta/entrar/")
    pagina.get_by_label("E-mail").fill("bruno@exemplo.test")
    pagina.get_by_label("Senha", exact=True).fill(SENHA)
    pagina.get_by_role("button", name="Entrar").click()
    expect(pagina.get_by_role("heading", name="Olá, Bruno")).to_be_visible()
    pagina.goto("/assinatura/")
    expect(pagina.get_by_role("heading", name="Teste grátis")).to_be_visible()
    conferir(pagina, "assinatura-teste")

    Assinatura.objects.filter(usuario=bruno).update(teste_ate=hoje())
    pagina.goto("/")
    expect(pagina.locator("main")).to_contain_text("O teste grátis vai até")
    conferir(pagina, "assinatura-aviso")

    Assinatura.objects.filter(usuario=bruno).update(teste_ate=hoje() - timedelta(days=1))
    pagina.goto("/despesas/")
    expect(pagina.get_by_role("heading", name="Uso encerrado")).to_be_visible()
    conferir(pagina, "assinatura-encerrada")

    pagina.get_by_role("button", name="Pagar o anual").click()
    destino = pagina.get_by_role("link", name="Ir para o Mercado Pago")
    assert destino.get_attribute("href") == mp.pagina
    conferir(pagina, "assinatura-ir-pagar")

    mp.pagar("1", mp.preferencias[0]["external_reference"], 249.9)
    pagina.goto("/assinatura/")
    pagina.get_by_role("button", name="Já paguei, conferir agora").click()
    expect(pagina.get_by_role("heading", name="Em dia")).to_be_visible()
    conferir(pagina, "assinatura-em-dia")
    pagina.goto("/despesas/")
    expect(pagina.get_by_role("heading", name="Despesas")).to_be_visible()

    for url, nome in (
        ("/ajuda/", "ajuda"),
        ("/termos/", "termos"),
        ("/privacidade/", "privacidade"),
    ):
        pagina.goto(url)
        expect(pagina.locator("main")).to_contain_text(
            "Mercado Pago" if nome != "ajuda" else "Assinatura"
        )
        conferir(pagina, f"{nome}-com-cobranca")
    assert Usuario.objects.count() == 2
