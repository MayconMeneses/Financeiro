"""Telas e avisos das cópias de segurança."""

import json
from datetime import datetime

import pytest

from apps.auditoria.models import Evento
from apps.copias import executar, pastas, situacao
from tests.conftest import SENHA, entrar
from tests.copias_apoio import CHAVE


@pytest.fixture
def com_arquivo(pasta):
    pasta.mkdir(parents=True)
    nome = pastas.novo_nome("teste", datetime(2026, 12, 23, 10, 0))
    (pasta / nome).write_bytes(b"conteudo cifrado")
    (pasta.parent / "fora.txt").write_text("não pode sair")
    return nome


def test_tela_lista_e_baixa_so_copias(com_arquivo, cliente_ana):
    pagina = cliente_ana.get("/copias/").content.decode()
    assert "23/12/2026 10:00" in pagina
    assert "ainda não guardou a chave" in pagina
    r = cliente_ana.get(f"/copias/baixar/{com_arquivo}/")
    assert b"".join(r.streaming_content) == b"conteudo cifrado"
    assert Evento.objects.filter(operacao="copia.baixada").count() == 1
    for ruim in (
        "estado.json",
        "..%2Ffora.txt",
        "..%5Cfora.txt",
        com_arquivo.replace("teste", "real"),
    ):
        assert cliente_ana.get(f"/copias/baixar/{ruim}/").status_code == 404, ruim


def test_chave_so_aparece_com_a_senha(com_arquivo, cliente_ana):
    r = cliente_ana.post("/copias/chave/", {"chave-senha_atual": "errada"})
    assert r.status_code == 422
    assert CHAVE not in r.content.decode()
    assert CHAVE not in cliente_ana.get("/copias/").content.decode()
    r = cliente_ana.post("/copias/chave/", {"chave-senha_atual": SENHA})
    assert CHAVE in r.content.decode()
    assert r["Cache-Control"] == "no-store, private"
    assert "ainda não guardou" not in cliente_ana.get("/copias/").content.decode()
    assert CHAVE not in json.dumps(list(Evento.objects.values("antes", "depois")))


def test_so_a_primeira_conta_mexe_nas_copias(com_arquivo, ana, bruno, monkeypatch):
    monkeypatch.setattr(executar, "rodar", lambda acao: pytest.fail("não podia executar"))
    cliente = entrar(email="bruno@exemplo.test")[0]
    assert cliente.get("/copias/").status_code == 404
    assert cliente.get(f"/copias/baixar/{com_arquivo}/").status_code == 404
    assert cliente.post("/copias/agora/").status_code == 404
    assert cliente.post("/copias/chave/", {"chave-senha_atual": SENHA}).status_code == 404


@pytest.mark.parametrize(("feita", "texto"), [(True, "Cópia feita"), (False, "Falta espaço")])
def test_copia_agora_diz_a_verdade(pasta, cliente_ana, monkeypatch, feita, texto):
    monkeypatch.setattr(executar, "rodar", lambda acao: (feita, "" if feita else "Falta espaço."))
    r = cliente_ana.post("/copias/agora/", follow=True)
    assert texto in r.content.decode()
    assert Evento.objects.filter(operacao="copia.feita").exists() is feita


def test_alerta_enquanto_as_copias_pedem_atencao(pasta, com_arquivo, ana, bruno, monkeypatch):
    assert situacao.aviso(ana) == ""  # neste ambiente não há cópia automática
    monkeypatch.setattr(situacao, "AUTOMATICOS", ("teste",))
    antiga, evento = "2026-12-01T10:00:00", Evento.objects.latest("pk").pk
    pastas.anotar("teste", ultima={"quando": antiga, "evento": evento - 1})
    assert "atrasada" in situacao.aviso(ana)
    pastas.anotar("teste", ultima={"quando": antiga, "evento": evento})
    assert "chave de recuperação" in situacao.aviso(ana)
    assert situacao.aviso(bruno) == ""
    pastas.anotar("teste", chave_vista=True)
    assert situacao.aviso(ana) == ""
    pastas.anotar("teste", fora_erro={"quando": antiga, "texto": "Sem pendrive."})
    assert situacao.aviso(ana) == "Sem pendrive."
    pastas.anotar("teste", erro={"quando": "2026-12-23T10:00:00", "texto": "Falhou."})
    assert situacao.aviso(ana) == "Falhou."
    cliente = entrar()[0]
    assert "Falhou." in cliente.get("/alertas/").content.decode()
