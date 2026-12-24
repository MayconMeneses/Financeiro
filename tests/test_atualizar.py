"""Instalação e atualização: nada muda no banco sem uma cópia testada antes."""

import subprocess

import pytest

from scripts import atualizar


@pytest.fixture
def chamadas(monkeypatch):
    feitas = []
    monkeypatch.setattr(atualizar, "aberto", lambda ambiente: False)
    monkeypatch.setattr(atualizar, "tem_dados", lambda ambiente: True)
    monkeypatch.setattr(atualizar.banco, "preparar", lambda: feitas.append("preparar"))
    monkeypatch.setattr(
        atualizar, "executar", lambda *comando, ambiente: feitas.append(" ".join(comando[:2]))
    )
    return feitas


def test_copia_e_testa_antes_de_migrar(chamadas):
    atualizar.atualizar("real")
    assert chamadas == [
        "preparar", "scripts/copia.py agora", "scripts/copia.py testar", "manage.py migrar",
    ]  # fmt: skip


def test_instalacao_nova_nao_tem_o_que_copiar(chamadas, monkeypatch):
    monkeypatch.setattr(atualizar, "tem_dados", lambda ambiente: False)
    atualizar.atualizar("real")
    assert chamadas == ["preparar", "manage.py migrar"]


def test_copia_que_falha_impede_a_migracao(chamadas, monkeypatch):
    def falhar(*comando, ambiente):
        chamadas.append(comando[0])
        raise subprocess.CalledProcessError(1, comando)

    monkeypatch.setattr(atualizar, "executar", falhar)
    with pytest.raises(subprocess.CalledProcessError):
        atualizar.atualizar("real")
    assert "manage.py" not in chamadas


def test_nao_mexe_com_o_sistema_aberto(chamadas, monkeypatch):
    monkeypatch.setattr(atualizar, "aberto", lambda ambiente: True)
    with pytest.raises(SystemExit, match="Feche a janela"):
        atualizar.atualizar("real")
    assert chamadas == []
