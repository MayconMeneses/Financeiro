"""Prazo, contratação e cancelamento, com o Mercado Pago simulado."""

from datetime import timedelta

import pytest

from apps.assinaturas import mercadopago, prazos
from apps.assinaturas.models import Assinatura, PagamentoAssinatura
from apps.contas.models import Usuario
from apps.dominio.datas import somar_meses
from apps.nucleo.tempo import hoje
from tests.conftest import SENHA, entrar
from tests.mercadopago_apoio import avisar

pytestmark = pytest.mark.django_db
PAINEL = "/assinatura/"


@pytest.fixture
def cliente(ana, bruno):
    """Bruno é cliente. Ana administra e não paga."""
    return entrar(email="bruno@exemplo.test")[0]


def dele(bruno) -> Assinatura:
    return Assinatura.objects.get(usuario=bruno)


def vencer_teste(cliente, bruno, dias=1):
    cliente.get(PAINEL)
    Assinatura.objects.filter(usuario=bruno).update(teste_ate=hoje() - timedelta(days=dias))


def assinar(cliente, email="pagador@exemplo.test"):
    return cliente.post(f"{PAINEL}mensal/", {"email": email})


def test_desligada_ninguem_paga_e_as_telas_nao_existem(cliente, bruno):
    assert cliente.get("/").status_code == 200
    assert cliente.get(PAINEL).status_code == 404
    assert assinar(cliente).status_code == 404
    assert avisar("payment", "1").status_code == 404
    assert not Assinatura.objects.exists()
    with pytest.raises(mercadopago.Indisponivel):
        mercadopago.ler_pagamento("1")


def test_teste_dura_sete_dias_e_nao_pede_cartao(mp, cliente, bruno):
    Usuario.objects.filter(pk=bruno.pk).update(criado_em="2020-01-01T00:00:00Z")
    assert cliente.get("/").status_code == 200  # conta antiga também ganha o teste
    assert dele(bruno).teste_ate == hoje() + timedelta(days=7)
    assert "Teste grátis" in cliente.get(PAINEL).content.decode()
    assert mp.pedidos == []
    Assinatura.objects.filter(usuario=bruno).update(teste_ate=hoje())
    assert "O teste grátis vai até" in cliente.get("/").content.decode()


def test_quem_administra_nao_paga(mp, ana):
    dela = entrar()[0]
    assert dela.get("/").status_code == 200
    assert dela.get(PAINEL).status_code == 404
    assert not Assinatura.objects.exists()


def test_vencido_bloqueia_so_o_uso(mp, cliente, bruno):
    vencer_teste(cliente, bruno)
    for url in ("/", "/despesas/", "/despesas/nova/", "/relatorios/", "/saldo/"):
        r = cliente.get(url)
        assert (r.status_code, r.url) == (302, PAINEL), url
    assert cliente.post("/despesas/nova/", {}).url == PAINEL
    for url in (PAINEL, "/conta/seguranca/", "/conta/dados/", "/ajuda/", "/privacidade/"):
        assert cliente.get(url).status_code == 200, url
    r = cliente.post("/conta/dados/baixar/", {"exportar-senha_atual": SENHA})
    assert r.status_code == 200
    assert b"".join(r.streaming_content)[:2] == b"PK"


def test_mensal_espera_o_fim_do_teste_e_leva_ao_mercado_pago(mp, cliente, bruno):
    r = assinar(cliente)
    assert 'href="https://www.mercadopago.com.br/subscriptions/checkout?id=mensal1"' in (
        r.content.decode()
    )
    enviado = mp.mensais["mensal1"]
    assert enviado["payer_email"] == "pagador@exemplo.test"
    assert enviado["auto_recurring"]["transaction_amount"] == 24.99
    assert enviado["auto_recurring"]["start_date"][:10] == str(dele(bruno).teste_ate)
    assert "bruno" not in enviado["external_reference"].lower()
    assert enviado["status"] == "pending"
    assert dele(bruno).pago_ate is None


def test_clicar_de_novo_nao_deixa_duas_assinaturas(mp, cliente, bruno):
    assinar(cliente)
    assinar(cliente, "outro@exemplo.test")
    assert [m["status"] for m in mp.mensais.values()] == ["cancelled", "pending"]
    mp.mensais["mensal2"]["status"] = "authorized"  # paga em outra aba, sem aviso ainda
    r = cliente.post(f"{PAINEL}mensal/", {"email": "x@exemplo.test"}, follow=True)
    assert "já está ativa" in r.content.decode()
    assert len(mp.mensais) == 2


def test_mensal_paga_renova_e_atrasa(mp, cliente, bruno):
    vencer_teste(cliente, bruno)
    assinar(cliente)
    assert "start_date" not in mp.mensais["mensal1"]["auto_recurring"]
    assert cliente.get("/").status_code == 302  # abrir o pagamento não libera nada
    mp.mensais["mensal1"]["status"] = "authorized"
    assert avisar("subscription_preapproval", "mensal1").status_code == 200
    assert cliente.get("/").status_code == 200  # até a primeira cobrança, por 3 dias
    mp.cobrar("mensal1", "101")
    assert avisar("subscription_authorized_payment", "9101").status_code == 200
    assert dele(bruno).pago_ate == somar_meses(hoje(), 1)
    mp.cobrar("mensal1", "102")
    avisar("subscription_authorized_payment", "9102")
    assert dele(bruno).pago_ate == somar_meses(somar_meses(hoje(), 1), 1)
    Assinatura.objects.filter(usuario=bruno).update(
        pago_ate=hoje() - timedelta(days=7), autorizada_em=hoje() - timedelta(days=90)
    )
    r = cliente.get("/")
    assert r.status_code == 200
    assert "O pagamento venceu" in r.content.decode()
    Assinatura.objects.filter(usuario=bruno).update(pago_ate=hoje() - timedelta(days=8))
    # Continuar "autorizada" no Mercado Pago não libera quem não pagou.
    assert dele(bruno).mensal_situacao == "authorized"
    assert cliente.get("/").status_code == 302


def test_espera_da_primeira_cobranca_vale_uma_vez(mp, cliente, bruno):
    vencer_teste(cliente, bruno, 30)
    Assinatura.objects.filter(usuario=bruno).update(autorizada_em=hoje() - timedelta(days=4))
    assinar(cliente)
    mp.mensais["mensal1"]["status"] = "authorized"
    avisar("subscription_preapproval", "mensal1")
    assert dele(bruno).mensal_situacao == "authorized"
    assert cliente.get("/").status_code == 302


@pytest.mark.parametrize(("dias", "situacao"), [(1, 200), (3, 200), (4, 302)])
def test_quem_assinou_no_teste_espera_a_cobranca_do_fim(mp, cliente, bruno, dias, situacao):
    assinar(cliente)
    mp.mensais["mensal1"]["status"] = "authorized"
    avisar("subscription_preapproval", "mensal1")
    Assinatura.objects.filter(usuario=bruno).update(
        teste_ate=hoje() - timedelta(days=dias), autorizada_em=hoje() - timedelta(days=dias + 7)
    )
    assert cliente.get("/").status_code == situacao


def test_cobranca_recusada_nao_libera(mp, cliente, bruno):
    vencer_teste(cliente, bruno)
    assinar(cliente)
    mp.cobrar("mensal1", "101", status="rejected", date_approved=None)
    assert avisar("subscription_authorized_payment", "9101").status_code == 200
    assert not PagamentoAssinatura.objects.exists()
    assert cliente.get("/").status_code == 302


def test_anual_por_pix_ou_cartao_cancela_o_mensal(mp, cliente, bruno):
    assinar(cliente)
    mp.mensais["mensal1"]["status"] = "authorized"
    avisar("subscription_preapproval", "mensal1")
    r = cliente.post(f"{PAINEL}anual/")
    assert "Ir para o Mercado Pago" in r.content.decode()
    pedido = mp.preferencias[0]
    assert pedido["items"][0]["unit_price"] == 249.9
    fora = {t["id"] for t in pedido["payment_methods"]["excluded_payment_types"]}
    assert fora == {"ticket", "atm"}  # Pix (bank_transfer) e cartão continuam
    mp.pagar("201", pedido["external_reference"], 249.9)
    assert avisar("payment", "201").status_code == 200
    a = dele(bruno)
    assert a.pago_ate == somar_meses(a.teste_ate, 12)  # os dias do teste não se perdem
    assert (a.mensal_situacao, mp.mensais["mensal1"]["status"]) == ("cancelled", "cancelled")
    assert "Assinar o mensal" not in cliente.get(PAINEL).content.decode()
    r = cliente.post(f"{PAINEL}mensal/", {"email": "x@exemplo.test"}, follow=True)
    assert "O plano anual ainda está valendo" in r.content.decode()


def test_cancelar_para_a_cobranca_e_mantem_o_pago(mp, cliente, bruno):
    assinar(cliente)
    mp.mensais["mensal1"]["status"] = "authorized"
    mp.cobrar("mensal1", "101")
    avisar("subscription_authorized_payment", "9101")
    pago = dele(bruno).pago_ate
    assert cliente.get(f"{PAINEL}cancelar/").status_code == 200
    assert mp.mensais["mensal1"]["status"] == "authorized"  # abrir a tela não cancela
    mp.fora_do_ar = True
    r = cliente.post(f"{PAINEL}cancelar/", follow=True)
    assert "não confirmou o cancelamento" in r.content.decode()
    assert dele(bruno).mensal_situacao == "authorized"
    mp.fora_do_ar = False
    cliente.post(f"{PAINEL}cancelar/")
    assert mp.mensais["mensal1"]["status"] == "cancelled"
    assert dele(bruno).pago_ate == pago
    assert cliente.get("/").status_code == 200


def test_excluir_a_conta_cancela_antes_e_nao_segue_sem_confirmar(mp, cliente, bruno):
    assinar(cliente)
    mp.mensais["mensal1"]["status"] = "authorized"
    mp.cobrar("mensal1", "101")
    avisar("subscription_authorized_payment", "9101")
    dados = {"excluir-senha_atual": SENHA, "excluir-confirmacao": "EXCLUIR"}
    mp.fora_do_ar = True
    r = cliente.post("/conta/dados/excluir/", dados)
    assert r.status_code == 503
    assert "a conta não foi excluída" in r.content.decode()
    assert Usuario.objects.filter(pk=bruno.pk).exists()
    mp.fora_do_ar = False
    assert cliente.post("/conta/dados/excluir/", dados).status_code == 302
    assert mp.mensais["mensal1"]["status"] == "cancelled"
    assert not Usuario.objects.filter(pk=bruno.pk).exists()
    assert not PagamentoAssinatura.objects.exists()
    assert avisar("subscription_authorized_payment", "9101").status_code == 200


@pytest.mark.parametrize("fora", [False, True])
def test_bloquear_a_conta_para_a_cobranca(mp, cliente, bruno, fora):
    from apps.assinaturas.rotina import conferir_todas

    assinar(cliente)
    mp.mensais["mensal1"]["status"] = "authorized"
    avisar("subscription_preapproval", "mensal1")
    mp.fora_do_ar = fora
    r = entrar()[0].post(f"/conta/contas/{bruno.pk}/bloquear/", follow=True)
    bruno.refresh_from_db()
    assert not bruno.is_active
    assert ("ainda não foi cancelada" in r.content.decode()) is fora
    mp.fora_do_ar = False
    assert conferir_todas() == 0
    assert mp.mensais["mensal1"]["status"] == "cancelled"


def test_mercado_pago_fora_do_ar_nao_derruba_a_tela(mp, cliente, bruno):
    mp.fora_do_ar = True
    for url in ("mensal/", "anual/", "conferir/"):
        r = cliente.post(f"{PAINEL}{url}", {"email": "x@exemplo.test"}, follow=True)
        assert r.status_code == 200
        assert "não respondeu como esperado" in r.content.decode(), url
    assert dele(bruno).mensal_situacao == ""


def test_pagina_de_pagamento_estranha_e_recusada(mp, cliente, bruno):
    for pagina in ("https://mercadopago.com.br.golpe.test/x", "http://www.mercadopago.com.br/x",
                   "javascript:alert(1)", "https://golpemercadopago.com/x"):  # fmt: skip
        mp.pagina = pagina
        r = cliente.post(f"{PAINEL}anual/", follow=True)
        assert "Ir para o Mercado Pago" not in r.content.decode(), pagina


def test_email_invalido_nao_chama_o_mercado_pago(mp, cliente, bruno):
    assert assinar(cliente, "nada").status_code == 422
    assert mp.pedidos == []


def test_prazo_so_conta_pagamento_valido(mp, cliente, bruno):
    cliente.get(PAINEL)
    a = dele(bruno)
    prazos.recalcular(a)
    assert a.pago_ate is None
    assert prazos.prazo(a).situacao == prazos.TESTE
