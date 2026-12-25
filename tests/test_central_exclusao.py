"""Exclusão de um cliente a pedido do painel central."""

import pytest
from django.test import Client

from apps.auditoria.models import Evento
from apps.central import rotina
from apps.central.models import LigacaoCentral
from apps.contas.models import Usuario
from tests.central_apoio import nova_chave, pedir, pedir_cadastro, resumo
from tests.conftest import SENHA

pytestmark = pytest.mark.django_db
SENHAS = {"nome": "Caio", "senha": SENHA, "senha_repetida": SENHA}


def excluir(cliente=42, prova=None, **mudancas):
    dados = {"action": "delete-account", "clientId": cliente, "operator": "operador.1"}
    return pedir("/central/contas/excluir/", dados | mudancas, **(prova or {}))


def ativado(central, cliente=42, email="caio@exemplo.test"):
    chave, acesso = nova_chave(), Client()
    central.resumos[chave] = resumo()
    codigo = pedir_cadastro(cliente, chave, email=email).json()["activationToken"]
    assert acesso.post(f"/central/ativar/{codigo}/", SENHAS).status_code == 200
    return acesso


def test_apaga_so_a_conta_do_cliente_e_derruba_o_acesso(central, ana):
    caio, eva = ativado(central), ativado(central, 43, "eva@exemplo.test")
    assert excluir().json() == {"deleted": True}
    assert set(Usuario.objects.values_list("email", flat=True)) == {ana.email, "eva@exemplo.test"}
    assert LigacaoCentral.objects.get().cliente == 43
    assert caio.get("/central/").url.startswith("/conta/entrar/")
    assert eva.get("/central/").status_code == 200
    assert Evento.objects.filter(operacao="central.exclusao").count() == 1
    assert rotina.atualizar_todas() == 0


def test_repetir_e_seguro_e_o_email_volta_a_valer(central, ana):
    ativado(central)
    assert [excluir().json()["deleted"] for _ in range(2)] == [True, False]
    ativado(central, 44)


def test_quem_nao_ativou_perde_o_link(central, ana):
    codigo = pedir_cadastro().json()["activationToken"]
    assert excluir().json() == {"deleted": True}
    assert Client().post(f"/central/ativar/{codigo}/", SENHAS).status_code != 200
    assert not LigacaoCentral.objects.exists()
    assert Usuario.objects.count() == 1


def test_a_conta_que_administra_nao_e_alcancada(central, ana):
    assert ana.administrador
    pedir_cadastro(email="outra@exemplo.test")
    LigacaoCentral.objects.update(conta=ana, ativacao_hash=None, ativacao_ate=None)
    assert excluir().status_code == 409
    assert Usuario.objects.filter(pk=ana.pk).exists()
    assert LigacaoCentral.objects.exists()


def test_sem_prova_ou_com_outra_acao_nada_e_apagado(central, ana):
    ativado(central)
    assert excluir(prova={"assinatura": "0" * 64}).status_code == 401
    for estranho in ({"action": "create-account"}, {"clientId": "42"}, {"clientId": True}):
        assert excluir(**estranho).status_code == 422
    assert pedir_cadastro(action="delete-account").status_code == 422
    assert Client().get("/central/contas/excluir/").status_code == 405
    assert Usuario.objects.filter(email="caio@exemplo.test").exists()


def test_desligado_o_endereco_nao_existe(ana):
    assert Client().post("/central/contas/excluir/").status_code == 404
