"""O sistema fechado mostra um aviso, sem nenhuma página da conta guardada no navegador."""

import pytest
from playwright.sync_api import expect

from tests.navegador import comecar, conferir

pytestmark = [pytest.mark.navegador, pytest.mark.usefixtures("banco_real")]

GUARDADOS = """async () => {
  const caixas = await caches.keys();
  const pedidos = await Promise.all(caixas.map(async (c) => (await caches.open(c)).keys()));
  return pedidos.flat().map((p) => new URL(p.url).pathname);
}"""


@pytest.fixture
def recusas_esperadas():
    return ["ERR_FAILED", "ERR_INTERNET_DISCONNECTED", "ERR_CONNECTION_REFUSED"]


def test_ajuda_e_sistema_fechado(pagina):
    comecar(pagina)
    pagina.goto("/ajuda/")
    conferir(pagina, "ajuda")
    pagina.evaluate("navigator.serviceWorker.ready.then(() => true)")
    pagina.goto("/")
    pagina.goto("/despesas/")
    pagina.wait_for_function("navigator.serviceWorker.controller !== null")
    guardados = pagina.evaluate(GUARDADOS)
    assert "/sistema-fechado/" in guardados
    assert all(g == "/sistema-fechado/" or g.startswith("/estatico/") for g in guardados)

    pagina.context.set_offline(True)
    pagina.goto("/despesas/")
    expect(pagina.get_by_role("heading", name="O sistema está fechado")).to_be_visible()
    conferir(pagina, "sistema-fechado")
    pagina.context.set_offline(False)
    pagina.get_by_role("link", name="Tentar de novo").click()
    expect(pagina.get_by_role("heading", name="Olá, Ana")).to_be_visible()
