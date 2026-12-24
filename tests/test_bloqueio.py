"""Bloquear corta o acesso de um cliente sem apagar nada. E o limite de comprovantes por conta."""

import pytest

from apps.auditoria.models import Evento
from apps.caixa.servicos import OperacaoInvalida
from apps.comprovantes import servicos as comprovantes
from apps.contas.models import CodigoRecuperacao, Usuario
from apps.despesas.models import Despesa
from tests.apoio import nova_despesa
from tests.conftest import entrar

pytestmark = pytest.mark.django_db
BRUNO = "bruno@exemplo.test"


def test_bloquear_sai_na_hora_e_reativar_devolve_tudo(cliente_ana, ana, bruno):
    nova_despesa(bruno)
    dele = entrar(email=BRUNO)[0]
    assert dele.get("/despesas/").status_code == 200
    r = cliente_ana.post(f"/conta/contas/{bruno.pk}/bloquear/", follow=True)
    assert "Bloqueada" in r.content.decode()
    assert dele.get("/despesas/").status_code == 302
    assert entrar(email=BRUNO)[1].status_code == 200  # continua na tela de entrada
    assert Despesa.objects.filter(usuario=bruno).count() == 1
    assert Evento.objects.filter(operacao="acesso.conta_bloqueada").count() == 2

    cliente_ana.post(f"/conta/contas/{bruno.pk}/reativar/")
    dele, r = entrar(email=BRUNO)
    assert r.status_code == 302
    assert dele.get("/despesas/").status_code == 200


def test_conta_bloqueada_nao_volta_trocando_a_senha(cliente_ana, bruno):
    from apps.contas.servicos import gerar_codigos, recuperar_senha

    codigo = gerar_codigos(bruno, "127.0.0.1")[0]
    cliente_ana.post(f"/conta/contas/{bruno.pk}/bloquear/")
    nova = "outra frase longa 83 azul"
    recuperar_senha(BRUNO, codigo, nova, "127.0.0.1")
    assert CodigoRecuperacao.objects.exclude(usado_em=None).count() == 1
    cliente, r = entrar(email=BRUNO, senha=nova)
    assert r.status_code == 200
    assert cliente.get("/").status_code == 302


def test_so_quem_administra_bloqueia_e_nunca_a_si_mesmo(cliente_ana, ana, bruno):
    dele = entrar(email=BRUNO)[0]
    for alvo in (ana, bruno):
        assert dele.post(f"/conta/contas/{alvo.pk}/bloquear/").status_code == 404
        assert dele.post(f"/conta/contas/{alvo.pk}/reativar/").status_code == 404
    assert cliente_ana.post(f"/conta/contas/{ana.pk}/bloquear/").status_code == 404
    assert cliente_ana.get(f"/conta/contas/{bruno.pk}/bloquear/").status_code == 405
    assert not Usuario.objects.filter(is_active=False).exists()


def test_comprovantes_tem_limite_por_conta(ana, monkeypatch):
    monkeypatch.setattr(comprovantes, "COTA", 20)
    with pytest.raises(OperacaoInvalida, match="200 MB"):
        comprovantes.anexar(
            ana, "despesa", nova_despesa(ana), "a.pdf", b"%PDF-1.7 " + b"x" * 30, "127.0.0.1"
        )
