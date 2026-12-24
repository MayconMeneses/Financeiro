"""Percurso da importação no Microsoft Edge, do arquivo ao lançamento criado."""

import pytest
from playwright.sync_api import expect

from apps.contas.models import Usuario
from tests.apoio import nova_despesa
from tests.navegador import comecar, conferir
from tests.test_importacao import HOJE, arquivo

pytestmark = [pytest.mark.navegador, pytest.mark.usefixtures("banco_real")]


def test_importar_extrato(pagina):
    comecar(pagina)
    nova_despesa(Usuario.objects.get(), 15_000, descricao="Internet")
    pagina.get_by_text("Mais", exact=True).click()
    pagina.get_by_role("link", name="Importar arquivo").click()
    conferir(pagina, "importar")
    dados = arquivo(
        f"{HOJE};PADARIA CENTRAL COM NOME MUITO LONGO E SEM ABREVIACAO LTDA 00012345;-12,50",
        f"{HOJE};Boleto internet;-150,00", f"{HOJE};Pagamento fatura;-90,00",
        f"{HOJE};Bico;80,00",
    )  # fmt: skip
    enviado = {"name": "extrato.csv", "mimeType": "text/csv", "buffer": dados}
    pagina.get_by_label("Arquivo CSV").set_input_files(enviado)
    pagina.get_by_role("button", name="Ler arquivo").click()
    conferir(pagina, "importar-colunas")
    if not pagina.get_by_label("Como a data está escrita").input_value():
        pagina.get_by_label("Como a data está escrita").select_option("dma")
    pagina.get_by_role("button", name="Ver prévia").click()
    expect(pagina.get_by_text("Parece pagamento de fatura")).to_be_visible()
    conferir(pagina, "importar-previa")
    for natureza in ("despesa", "receita"):
        campo = pagina.get_by_label("Categoria para as linhas que estão sem")
        opcoes = campo.locator("option").all_inner_texts()
        campo.select_option(next(o for o in opcoes if o.endswith(f"({natureza})")))
        pagina.get_by_role("button", name="Aplicar").click()
    pagina.get_by_role("button", name="Salvar e ir para a confirmação").click()
    conferir(pagina, "importar-confirmar")
    pagina.get_by_role("button", name="Importar 3 linhas").click()
    expect(pagina.get_by_role("heading", name="Importação concluída")).to_be_visible()
    conferir(pagina, "importar-resultado")
    pagina.goto("/")
    expect(pagina.locator(".numeros").first).to_contain_text("R$ 417,50")
