"""Os avisos do Mercado Pago: quem pode mandar, o que é aceito e o que se repete."""

import http.client
from datetime import timedelta

import pytest
from django.test import Client
from django.utils import timezone

from apps.assinaturas import mercadopago, rotina, servicos
from apps.assinaturas.models import Assinatura, PagamentoAssinatura
from apps.auditoria.models import Evento
from apps.caixa.servicos import OperacaoInvalida
from apps.dominio.datas import somar_meses
from apps.nucleo.tempo import hoje
from tests.conftest import criar_usuario, entrar
from tests.isolamento_apoio import regras_reais
from tests.mercadopago_apoio import AVISO, avisar

pytestmark = pytest.mark.django_db
PAINEL = "/assinatura/"


@pytest.fixture
def cliente(mp, ana, bruno):
    """Bruno com o teste já vencido: qualquer liberação vem de um pagamento."""
    acesso = entrar(email="bruno@exemplo.test")[0]
    acesso.get(PAINEL)
    Assinatura.objects.update(teste_ate=hoje() - timedelta(days=30))
    return acesso


def anual(bruno) -> str:
    return "a-" + Assinatura.objects.get(usuario=bruno).referencia


def pago_ate(bruno):
    return Assinatura.objects.get(usuario=bruno).pago_ate


def test_aviso_sem_assinatura_valida_nao_consulta_nada(mp, cliente, bruno):
    mp.pagar("1", anual(bruno), 249.9)
    assert avisar("payment", "1", segredo="outro").status_code == 401
    assert avisar("payment", "1", assinado="2").status_code == 401
    assert Client().post(f"{AVISO}?data.id=1&type=payment").status_code == 401
    torto = {"x-signature": "ts=1,v1", "x-request-id": "r"}
    assert Client().post(f"{AVISO}?data.id=1", headers=torto).status_code == 401
    acento = {"x-signature": "ts=1,v1=\xe7", "x-request-id": "r"}
    assert Client().post(f"{AVISO}?data.id=1", headers=acento).status_code == 401
    assert Client().get(AVISO).status_code == 405
    assert mp.pedidos == []
    assert pago_ate(bruno) is None


def test_corpo_do_aviso_nunca_e_usado(mp, cliente, bruno):
    """O aviso diz aprovado, mas a consulta diz recusado: vale a consulta."""
    mp.pagar("1", anual(bruno), 249.9, status="rejected")
    assert avisar("payment", "1").status_code == 200
    assert pago_ate(bruno) is None


def test_aviso_repetido_nao_soma_prazo(mp, cliente, bruno):
    mp.pagar("1", anual(bruno), 249.9)
    for _ in range(3):
        assert avisar("payment", "1").status_code == 200
    assert PagamentoAssinatura.objects.count() == 1
    assert pago_ate(bruno) == somar_meses(hoje(), 12)
    assert Evento.objects.filter(operacao="assinatura.pagamento").count() == 1


def test_avisos_fora_de_ordem_dao_o_mesmo_prazo(mp, cliente, bruno):
    agora = timezone.now()
    mp.pagar("1", anual(bruno), 249.9, agora - timedelta(days=20))
    mp.pagar("2", anual(bruno), 249.9, agora)
    avisar("payment", "2")
    avisar("payment", "1")
    assert pago_ate(bruno) == somar_meses(hoje() - timedelta(days=20), 24)


@pytest.mark.parametrize("situacao", ["refunded", "charged_back", "cancelled"])
def test_devolucao_tira_o_prazo(mp, cliente, bruno, situacao):
    mp.pagar("1", anual(bruno), 249.9)
    avisar("payment", "1")
    assert cliente.get("/").status_code == 200
    mp.pagamentos["1"]["status"] = "in_mediation"
    avisar("payment", "1")
    assert cliente.get("/").status_code == 200  # disputa aberta ainda não decide nada
    mp.pagamentos["1"]["status"] = situacao
    avisar("payment", "1")
    assert pago_ate(bruno) is None
    assert cliente.get("/").status_code == 302
    assert "Devolvido ou cancelado" in cliente.get(PAINEL).content.decode()


@pytest.mark.parametrize(
    "troca",
    [
        {"transaction_amount": 1}, {"transaction_amount": 24.99}, {"transaction_amount": "NaN"},
        {"currency_id": "ARS"}, {"date_approved": None}, {"date_approved": "ontem"},
    ],
)  # fmt: skip
def test_valor_moeda_ou_data_estranhos_nao_liberam(mp, cliente, bruno, troca):
    mp.pagar("1", anual(bruno), 249.9)
    mp.pagamentos["1"] |= troca
    assert avisar("payment", "1").status_code == 200
    assert pago_ate(bruno) is None


def test_referencia_precisa_conferir_por_inteiro(mp, cliente, ana, bruno):
    certa = anual(bruno)
    for ref in (certa[:-1] + ("b" if certa[-1] == "a" else "a"), certa.upper(), None, 5, "a-1",
                f"a-{ana.pk}-{certa.rsplit('-', 1)[1]}", f"a-999999-{'x' * 24}"):  # fmt: skip
        mp.pagar("1", ref, 249.9)
        assert avisar("payment", "1").status_code == 200, ref
    assert not PagamentoAssinatura.objects.exists()


def test_pagamento_de_um_nao_libera_outro(mp, cliente, bruno):
    caio = criar_usuario("Caio")
    dele = entrar(email="caio@exemplo.test")[0]
    dele.get(PAINEL)
    mp.pagar("1", anual(bruno), 249.9)
    avisar("payment", "1")
    assert pago_ate(caio) is None
    assert "249,90" in cliente.get(PAINEL).content.decode()
    assert "<h2>Pagamentos</h2>" not in dele.get(PAINEL).content.decode()


def test_mercado_pago_fora_do_ar_pede_novo_envio(mp, cliente, bruno):
    mp.pagar("1", anual(bruno), 249.9)
    mp.fora_do_ar = True
    assert avisar("payment", "1").status_code == 503
    mp.fora_do_ar = False
    assert avisar("payment", "1").status_code == 200
    assert pago_ate(bruno)


def test_numero_desconhecido_ou_tipo_novo_nao_e_erro(mp, cliente):
    assert avisar("payment", "123456").status_code == 200
    assert avisar("subscription_preapproval", "nada").status_code == 200
    assert avisar("outro_assunto", "1").status_code == 200
    assert avisar("payment", "..%2F..%2Fusers%2Fme", assinado="../../users/me").status_code == 200
    assert all(".." not in caminho for _, caminho, _ in mp.pedidos)


def test_assinatura_repetida_e_cancelada(mp, cliente, bruno):
    """Duas assinaturas pagas ao mesmo tempo: fica a primeira, e a outra não cobra."""
    cliente.post(f"{PAINEL}mensal/", {"email": "x@exemplo.test"})
    mp.mensais["mensal1"]["status"] = "authorized"
    avisar("subscription_preapproval", "mensal1")
    mp.mensais["mensal2"] = {**mp.mensais["mensal1"], "id": "mensal2"}
    avisar("subscription_preapproval", "mensal2")
    assert mp.mensais["mensal2"]["status"] == "cancelled"
    assert Assinatura.objects.get(usuario=bruno).mensal_numero == "mensal1"


def test_conferir_encontra_o_que_o_aviso_perdeu(mp, cliente, bruno):
    cliente.post(f"{PAINEL}mensal/", {"email": "x@exemplo.test"})
    mp.mensais["mensal1"]["status"] = "authorized"
    mp.cobrar("mensal1", "101")
    r = cliente.post(f"{PAINEL}conferir/", follow=True)
    assert "Em dia" in r.content.decode()
    assert pago_ate(bruno) == somar_meses(hoje(), 1)
    antes = len(mp.pedidos)
    r = cliente.post(f"{PAINEL}conferir/", follow=True)
    assert "Acabamos de conferir" in r.content.decode()
    assert len(mp.pedidos) == antes


def test_conferir_encontra_a_ultima_cobranca_depois_de_cancelar(mp, cliente, bruno):
    cliente.post(f"{PAINEL}mensal/", {"email": "x@exemplo.test"})
    mp.mensais["mensal1"]["status"] = "authorized"
    avisar("subscription_preapproval", "mensal1")
    mp.cobrar("mensal1", "101")
    cliente.post(f"{PAINEL}cancelar/")
    assert pago_ate(bruno) is None
    cliente.post(f"{PAINEL}conferir/")
    assert pago_ate(bruno) == somar_meses(hoje(), 1)


@pytest.mark.parametrize("erro", [http.client.BadStatusLine("x"), http.client.IncompleteRead(b"")])
def test_conexao_interrompida_vira_aviso_e_nao_erro_500(mp, cliente, monkeypatch, erro):
    def cair(*args, **kwargs):
        raise erro

    monkeypatch.setattr(mercadopago, "_abrir", cair)
    r = cliente.post(f"{PAINEL}anual/", follow=True)
    assert "não respondeu como esperado" in r.content.decode()


def test_uma_conta_com_erro_nao_para_a_rotina(mp, cliente, bruno, monkeypatch):
    caio = criar_usuario("Caio")
    dele = entrar(email="caio@exemplo.test")[0]
    for acesso in (cliente, dele):
        acesso.post(f"{PAINEL}anual/")
    mp.pagar("1", anual(caio), 249.9)
    certo = servicos.conferir

    def conferir(usuario):
        if usuario == bruno:
            raise Assinatura.DoesNotExist
        certo(usuario)

    monkeypatch.setattr(servicos, "conferir", conferir)
    assert rotina.conferir_todas() == 1
    assert pago_ate(caio)


def test_rotina_confere_com_as_regras_reais_do_banco(mp, cliente, bruno):
    caio = criar_usuario("Caio")
    entrar(email="caio@exemplo.test")[0].get(PAINEL)
    cliente.post(f"{PAINEL}anual/")
    mp.pagar("1", anual(bruno), 249.9)
    with regras_reais():
        assert rotina.conferir_todas() == 0
    assert pago_ate(bruno) == somar_meses(hoje(), 12)
    assert pago_ate(caio) is None
    mp.fora_do_ar = True
    assert rotina.conferir_todas() == 1


def test_dois_pedidos_ao_mesmo_tempo_nao_criam_duas(mp, cliente, bruno):
    from django.db import connections

    outra = connections["default"].copy()
    try:
        with outra.cursor() as c:
            c.execute("SELECT pg_advisory_lock(%s, %s)", [servicos._TRAVA, bruno.pk])
        with pytest.raises(OperacaoInvalida, match="em andamento"):
            servicos.assinar_mensal(bruno, "x@exemplo.test", "https://exemplo.test/")
        with outra.cursor() as c:
            c.execute("SELECT pg_advisory_unlock(%s, %s)", [servicos._TRAVA, bruno.pk])
    finally:
        outra.close()
    assert mp.pedidos == []
    servicos.assinar_mensal(bruno, "x@exemplo.test", "https://exemplo.test/")
    assert len(mp.mensais) == 1
