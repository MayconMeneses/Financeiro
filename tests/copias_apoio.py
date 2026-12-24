"""Pasta, segredos e chave próprios para os testes de cópia."""

import pytest
from django.db import connection

from apps.copias import pastas
from scripts import banco

CHAVE = "ABCD-EFGH-IJKL-MNOP-QRST-UVWX-YZ23-4567"
ATUAL = str(connection.settings_dict["NAME"])


@pytest.fixture
def pasta(tmp_path, monkeypatch):
    """Nenhum teste escreve na pasta de cópias de verdade nem nos segredos."""
    segredos = tmp_path / "segredos"
    segredos.mkdir()
    for nome in ("teste.env", "teste.dono.env"):
        texto = (banco.SEGREDOS / nome).read_text(encoding="utf-8")
        (segredos / nome).write_text(texto, encoding="utf-8")
    monkeypatch.setattr(banco, "SEGREDOS", segredos)
    monkeypatch.setattr(banco, "RAIZ", tmp_path)
    pastas.gravar_segredos("teste", FIN_BANCO_NOME=ATUAL, FIN_CHAVE_COPIAS=CHAVE)
    return tmp_path / "copias" / "teste"


@pytest.fixture
def administrador(senha_do_administrador, pasta):
    """Só os testes que criam bancos usam a credencial de administrador."""
    (banco.SEGREDOS / "administrador_banco.txt").write_text(
        senha_do_administrador, encoding="utf-8"
    )


@pytest.fixture(scope="session")
def senha_do_administrador():
    return (banco.SEGREDOS / "administrador_banco.txt").read_text(encoding="utf-8")
