"""Cópias, exportação completa e exclusão da conta pelo navegador, de ponta a ponta."""

import json
import zipfile

import pytest
from django.db import connection
from playwright.sync_api import expect

from apps.contas.models import Usuario
from apps.copias import executar, pastas, rotina
from tests.conftest import SENHA
from tests.copias_apoio import CHAVE
from tests.navegador import comecar, conferir

pytestmark = pytest.mark.navegador


@pytest.fixture
def copias_isoladas(tmp_path, monkeypatch):
    """O botão usa a rotina de verdade, mas em uma pasta e com uma chave só do teste."""
    reais = pastas.ler_segredos("teste")

    proprias = reais | {
        "FIN_BANCO_NOME": str(connection.settings_dict["NAME"]),
        "FIN_CHAVE_COPIAS": CHAVE,
    }
    ler = pastas.ler_segredos
    monkeypatch.setattr(
        pastas, "ler_segredos", lambda a, *, dono=False: ler(a, dono=True) if dono else proprias
    )
    monkeypatch.setattr(pastas, "pasta", lambda ambiente: tmp_path / ambiente)

    def rodar(acao):
        if acao == "agora":
            rotina.copiar("teste")
        else:
            for copia in pastas.listar("teste"):
                copia.caminho.unlink()
        return True, ""

    monkeypatch.setattr(executar, "rodar", rodar)


@pytest.mark.parametrize("recusas_esperadas", [["status of 422"]])
def test_copiar_exportar_e_excluir(copias_isoladas, banco_real, pagina, recusas_esperadas):
    comecar(pagina)
    pagina.get_by_text("Mais", exact=True).click()
    pagina.get_by_role("link", name="Cópias de segurança").click()
    expect(pagina.get_by_text("Nenhuma cópia ainda")).to_be_visible()
    conferir(pagina, "copias-vazia")
    pagina.get_by_role("button", name="Fazer uma cópia agora").click()
    expect(pagina.get_by_text("Cópia feita e conferida")).to_be_visible()
    conferir(pagina, "copias")
    with pagina.expect_download() as baixada:
        pagina.get_by_role("link", name="Baixar a cópia").click()
    assert pastas.NOME.match(baixada.value.suggested_filename)

    pagina.get_by_label("Senha atual").fill("errada")
    pagina.get_by_role("button", name="Mostrar a chave").click()
    expect(pagina.get_by_text("A senha atual não confere")).to_be_visible()
    pagina.get_by_label("Senha atual").fill(SENHA)
    pagina.get_by_role("button", name="Mostrar a chave").click()
    expect(pagina.get_by_text(CHAVE)).to_be_visible()
    conferir(pagina, "copias-chave")
    pagina.get_by_role("link", name="Já guardei a chave").click()

    pagina.get_by_text("Mais", exact=True).click()
    pagina.get_by_role("link", name="Seus dados").click()
    conferir(pagina, "seus-dados")
    exportar = pagina.locator("form", has_text="Baixar meus dados")
    exportar.get_by_label("Senha atual").fill(SENHA)
    with pagina.expect_download() as baixado:
        exportar.get_by_role("button").click()
    with zipfile.ZipFile(baixado.value.path()) as pacote:
        assert pacote.testzip() is None
        assert len(json.loads(pacote.read("dados.json"))["usuario"]) == 1

    excluir = pagina.locator("form", has_text="Excluir a conta")
    excluir.get_by_label("Senha atual").fill(SENHA)
    excluir.get_by_role("button").click()
    assert Usuario.objects.exists()
    expect(pagina.get_by_role("heading", name="Excluir a conta")).to_be_visible()
    conferir(pagina, "excluir-erro")
    excluir.get_by_label("Senha atual").fill(SENHA)
    excluir.get_by_label("Digite EXCLUIR").fill("EXCLUIR")
    excluir.get_by_label("Apagar também as cópias").check()
    excluir.get_by_role("button").click()
    expect(pagina.get_by_text("Conta excluída")).to_be_visible()
    expect(pagina.get_by_text("As cópias de segurança deste computador")).to_be_visible()
    assert not Usuario.objects.exists()
    assert pastas.listar("teste") == []
