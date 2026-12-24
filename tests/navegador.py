"""Apoio aos percursos no Microsoft Edge, com servidor e banco de verdade."""

import os
from pathlib import Path
from threading import Thread
from time import monotonic
from urllib.request import urlopen

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import expect, sync_playwright
from waitress.server import create_server

from config.wsgi import application
from scripts.servir import LIMITES

LARGURAS = (320, 375, 768, 1024, 1920)
CAPTURAS = os.environ.get("CAPTURAS")


@pytest.fixture(scope="module")
def endereco():
    servidor = create_server(application, host="127.0.0.1", port=0, threads=4, **LIMITES)
    Thread(target=servidor.run, daemon=True).start()
    # Carrega rotas e modelos antes: senão o primeiro percurso pagaria essa espera sozinho.
    with urlopen(f"http://127.0.0.1:{servidor.effective_port}/ajuda/", timeout=60) as resposta:
        resposta.read()
    yield f"http://localhost:{servidor.effective_port}"
    servidor.close()


def _esperar_abertura(navegador, pagina_livre) -> None:
    """Três partes abrem o Edge juntas e disputam o computador só nesse começo.

    Os percursos começam quando uma página abre em tempo normal. Os limites deles não mudam.
    """
    aba = navegador.new_page()
    fim = monotonic() + 60
    while monotonic() < fim:
        inicio = monotonic()
        aba.goto(pagina_livre, timeout=60_000)
        if monotonic() - inicio < 1:
            break
    aba.close()


@pytest.fixture(scope="module")
def edge(endereco):
    # O Playwright mantém um laço assíncrono nesta thread; o ORM só é usado de forma síncrona.
    os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "1"
    with sync_playwright() as p:
        navegador = p.chromium.launch(channel="msedge")
        _esperar_abertura(navegador, f"{endereco}/ajuda/")
        yield navegador
        navegador.close()
    del os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"]


@pytest.fixture
def recusas_esperadas():
    """Um teste que envia dados errados de propósito troca por ["status of 422"]."""
    return []


@pytest.fixture
def pagina(edge, endereco, recusas_esperadas):
    contexto = edge.new_context(base_url=endereco, locale="pt-BR")
    contexto.set_default_timeout(8000)
    aba = contexto.new_page()
    problemas = []
    aba.on("console", lambda m: problemas.append(m.text) if m.type == "error" else None)
    aba.on("pageerror", lambda e: problemas.append(str(e)))
    yield aba
    contexto.close()
    assert not [p for p in problemas if not any(r in p for r in recusas_esperadas)]


def criar_conta(aba):
    from tests.conftest import SENHA

    aba.goto("/")
    aba.get_by_label("Como quer ser chamado").fill("Ana")
    aba.get_by_label("E-mail").fill("ana@exemplo.test")
    aba.get_by_label("Senha", exact=True).fill(SENHA)
    aba.get_by_label("Repita a senha").fill(SENHA)
    aba.get_by_role("button", name="Criar conta").click()
    expect(aba.get_by_role("heading", name="Guarde seus códigos")).to_be_visible()
    return aba.locator(".codigos code").all_inner_texts()


def conferir(aba, nome):
    violacoes = Axe().run(aba).response["violations"]
    assert not violacoes, (nome, [(v["id"], v["nodes"][0]["html"]) for v in violacoes])
    for largura in LARGURAS:
        aba.set_viewport_size({"width": largura, "height": 800})
        sobra = aba.evaluate("document.documentElement.scrollWidth - innerWidth")
        assert sobra <= 0, f"{nome} rola para o lado em {largura}px"
        baixos = aba.evaluate(
            "[...document.querySelectorAll('button, input:not([type=hidden]), select, summary,"
            " .botao, .secundario, .topo a')]"
            ".map(e => ['checkbox', 'radio'].includes(e.type) ? e.labels[0] : e)"
            ".filter(e => e.checkVisibility())"
            ".filter(e => e.getBoundingClientRect().height < 44).map(e => e.outerHTML)"
        )
        assert not baixos, (nome, largura, baixos)
        if CAPTURAS and largura in (375, 1024):
            aba.screenshot(path=Path(CAPTURAS) / f"{nome}-{largura}.png", full_page=True)


def comecar(aba, saldo="500,00"):
    """Cria a conta e informa o saldo inicial."""
    criar_conta(aba)
    aba.get_by_role("link", name="Já guardei os códigos").click()
    aba.get_by_label("Quanto dinheiro você tem").fill(saldo)
    aba.get_by_role("button", name="Gravar").click()
    expect(aba.get_by_role("heading", name="Olá, Ana")).to_be_visible()
