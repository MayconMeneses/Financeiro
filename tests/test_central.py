import pytest
from django.core.exceptions import ImproperlyConfigured
from django.test import Client
from django.utils import timezone

from apps.assinaturas.mercadopago import Indisponivel
from apps.caixa.servicos import configurar
from apps.central import rotina, servicos
from apps.central.models import LigacaoCentral, SituacaoCentral
from apps.contas.models import Convite, Usuario
from apps.nucleo.tempo import hoje
from config.ambiente import conferir_central
from tests.central_apoio import nova_chave, pedir_cadastro, resumo
from tests.conftest import SENHA, criar_usuario

pytestmark = pytest.mark.django_db
SENHAS = {"nome": "Caio", "senha": SENHA, "senha_repetida": SENHA}


@pytest.fixture
def caio(central, ana):
    """Cliente cadastrado pelo painel e com a conta ativada."""
    chave = nova_chave()
    central.resumos[chave] = resumo()
    codigo = pedir_cadastro(chave=chave).json()["activationToken"]
    acesso = Client()
    assert acesso.post(f"/central/ativar/{codigo}/", SENHAS).status_code == 200
    acesso.chave = chave
    dados = {"saldo_inicial": 0, "data_inicial": hoje(), "renda_referencia": 0,
             "meta_guardar": 0, "percentual_guardar": 50}  # fmt: skip
    configurar(Usuario.objects.get(email="caio@exemplo.test"), dados, "127.0.0.1")
    return acesso


def mudar(central, acesso, **mudancas):
    central.resumos[acesso.chave] = resumo(**mudancas)
    assert rotina.atualizar_todas() == 0


def test_cadastro_ativacao_e_acesso(central, caio):
    usuario = Usuario.objects.get(email="caio@exemplo.test")
    assert not usuario.administrador
    assert "Teste grátis" in caio.get("/central/").content.decode()
    assert SituacaoCentral.objects.get(usuario=usuario).centavos == 2499
    assert central.ativada == int(usuario.criado_em.timestamp() * 1000)


def test_o_cadastro_nao_cria_conta_nem_guarda_a_chave_aberta(central, ana):
    chave = nova_chave()
    r = pedir_cadastro(chave=chave)
    assert r.status_code == 201
    assert not Usuario.objects.filter(email="caio@exemplo.test").exists()
    ligacao = LigacaoCentral.objects.get(cliente=42)
    assert chave.encode() not in bytes(ligacao.chave_cifrada)
    assert r.json()["activationToken"] != ligacao.ativacao_hash


def test_o_link_vale_uma_vez_e_por_72_horas(central, ana):
    codigo = pedir_cadastro().json()["activationToken"]
    LigacaoCentral.objects.update(ativacao_ate=timezone.now())
    assert Client().get(f"/central/ativar/{codigo}/").status_code == 410
    novo = pedir_cadastro().json()["activationToken"]
    assert Client().get(f"/central/ativar/{codigo}/").status_code == 410
    central.recusar = 503  # sem o painel, a ativação ainda funciona
    assert Client().post(f"/central/ativar/{novo}/", SENHAS).status_code == 200
    assert Client().post(f"/central/ativar/{novo}/", SENHAS).status_code == 410
    assert Usuario.objects.count() == 2


def test_senha_fraca_nao_ativa_nem_registra_o_link(central, ana, caplog):
    codigo = pedir_cadastro().json()["activationToken"]
    dados = {"nome": "Caio", "senha": "123", "senha_repetida": "123"}
    r = Client().post(f"/central/ativar/{codigo}/", dados)
    assert "senha" in r.context["form"].errors
    assert codigo not in caplog.text
    assert Usuario.objects.count() == 1


def test_reenvio_com_conta_criada_so_troca_a_chave(central, caio):
    antes = Usuario.objects.get(email="caio@exemplo.test")
    chave = nova_chave()
    r = pedir_cadastro(chave=chave, email="outro@exemplo.test", name="Outro")
    assert (r.status_code, r.json()["activationToken"]) == (200, None)
    assert r.json()["accessCreatedAt"]
    depois = Usuario.objects.get(pk=antes.pk)
    assert (depois.email, depois.password) == (antes.email, antes.password)
    central.resumos[chave] = resumo()
    assert rotina.atualizar_todas() == 0


def test_nao_alcanca_conta_que_ja_existe(central, ana):
    senha = ana.password
    r = pedir_cadastro(email=ana.email.upper())
    assert (r.status_code, r.json()["code"]) == (409, "email_taken")
    ana.refresh_from_db()
    assert ana.password == senha
    assert not LigacaoCentral.objects.exists()
    pedir_cadastro(cliente=1)
    assert pedir_cadastro(cliente=2).status_code == 409


@pytest.mark.parametrize(
    "mudanca",
    [{"assinatura": "0" * 64}, {"momento": 1}, {"momento": 99999999999}, {"numero": "curto"}],
)
def test_pedido_sem_prova_e_recusado(central, ana, mudanca):
    assert pedir_cadastro(**mudanca).status_code == 401
    assert not LigacaoCentral.objects.exists()


def test_o_mesmo_pedido_nao_vale_duas_vezes(central, ana):
    assert pedir_cadastro(numero="a" * 32).status_code == 201
    assert pedir_cadastro(numero="a" * 32).status_code == 401


def test_limite_de_pedidos_por_minuto(central, ana):
    codigos = [pedir_cadastro().status_code for _ in range(11)]
    assert codigos == [201, *[200] * 9, 429]


@pytest.mark.parametrize(
    "mudanca",
    [{"action": "delete"}, {"cliente": True}, {"cliente": 0}, {"name": " "}, {"name": "a\nb"},
     {"email": "sem-arroba"}, {"chave": "curta"}, {"name": None}],
)  # fmt: skip
def test_dados_estranhos_sao_recusados(central, ana, mudanca):
    assert pedir_cadastro(**mudanca).status_code == 422
    assert not LigacaoCentral.objects.exists()


def test_bloqueio_e_liberacao_vem_do_painel(central, caio):
    for situacao in ("ended", "suspended", "past_due", "canceled"):
        mudar(central, caio, status=situacao, blocked=True)
        assert caio.get("/despesas/").url == "/central/"
        assert caio.get("/central/").status_code == 200
        assert caio.get("/conta/dados/").status_code == 200
        mudar(central, caio, status="active")
        assert caio.get("/despesas/").status_code == 200


def test_atraso_avisa_sem_bloquear(central, caio):
    mudar(central, caio, status="past_due", graceEndsAt=resumo()["currentPeriodEnd"])
    assert "O pagamento venceu." in caio.get("/despesas/").content.decode()


def test_painel_fora_do_ar_mantem_a_ultima_situacao(central, caio):
    mudar(central, caio, status="ended", blocked=True)
    for codigo in (401, 500):
        central.recusar = codigo
        assert rotina.atualizar_todas() == 1
        assert caio.get("/despesas/").status_code == 302
    central.recusar = 0
    mudar(central, caio, status="active")
    central.recusar = 401
    rotina.atualizar_todas()
    assert caio.get("/despesas/").status_code == 200


@pytest.mark.parametrize(
    "mudanca",
    [{"blocked": "false"}, {"blocked": None}, {"amountCents": -1}, {"amountCents": True},
     {"status": ""}, {"currentPeriodEnd": 2**60}, {"planKey": "a b"}, {"autoBilling": 1}],
)  # fmt: skip
def test_resumo_estranho_nao_muda_nada(central, caio, mudanca):
    central.resumos[caio.chave] = resumo(status="ended", blocked=True) | mudanca
    assert rotina.atualizar_todas() == 1
    assert caio.get("/despesas/").status_code == 200


def test_cada_cliente_so_recebe_a_propria_situacao(central, caio):
    chave = nova_chave()
    central.resumos[chave] = resumo(status="ended", blocked=True, amountCents=9900)
    codigo = pedir_cadastro(cliente=43, chave=chave, email="duda@exemplo.test").json()
    duda = Client()
    duda.post(f"/central/ativar/{codigo['activationToken']}/", SENHAS)
    assert "99,00" in duda.get("/central/").content.decode()
    assert "99,00" not in caio.get("/central/").content.decode()
    assert duda.get("/despesas/").status_code == 302
    assert caio.get("/despesas/").status_code == 200


def test_quem_assina_no_teste_nao_le_que_ja_pagou(central, caio):
    mudar(central, caio, status="active", autoBilling=True)
    tela = caio.get("/central/").content.decode()
    assert "Seu uso está garantido até" in tela
    assert "já foi pago" not in tela


def test_pagar_leva_so_ao_mercado_pago(central, caio):
    r = caio.post("/central/pagar/", {"email": "paga@exemplo.test"})
    assert central.pagina in r.content.decode()
    acao, chave, corpo = central.pedidos[-1]
    assert (acao, chave) == ("billing.changePlan", caio.chave)
    assert corpo == {"planKey": "financeiro", "payerEmail": "paga@exemplo.test",
                     "backUrl": "http://testserver/central/"}  # fmt: skip
    central.pagina = "https://mercadopago.com.br.golpe.test/"
    r = caio.post("/central/pagar/", {"email": "paga@exemplo.test"})
    assert r.status_code == 302


@pytest.mark.parametrize(
    "mudanca",
    [{"status": "suspended", "blocked": True}, {"amountCents": 0}, {"autoBilling": True}],
)
def test_sem_nada_a_pagar_nao_abre_cobranca(central, caio, mudanca):
    mudar(central, caio, **mudanca)
    caio.post("/central/pagar/", {"email": "paga@exemplo.test"})
    assert central.pedidos[-1][0] == "financeiro.billingSummary"


def test_cancelar_so_confirma_com_a_resposta_do_painel(central, caio):
    central.recusar = 500
    r = caio.post("/central/cancelar/", follow=True)
    assert "não foi confirmado" in r.content.decode()
    central.recusar = 0
    r = caio.post("/central/cancelar/", follow=True)
    assert "Assinatura cancelada" in r.content.decode()


def test_excluir_a_conta_encerra_a_cobranca_antes(central, caio):
    dados = {"excluir-senha_atual": SENHA, "excluir-confirmacao": "EXCLUIR"}
    for falha in ({"closed": False}, {}, None):
        central.fechado = falha
        assert caio.post("/conta/dados/excluir/", dados).status_code == 503
        assert Usuario.objects.filter(email="caio@exemplo.test").exists()
    central.fechado = {"closed": True}
    assert caio.post("/conta/dados/excluir/", dados).status_code == 302
    assert not Usuario.objects.filter(email="caio@exemplo.test").exists()
    assert not LigacaoCentral.objects.exists()


def test_com_a_ligacao_desligada_nao_se_perde_uma_cobranca(central, caio, settings):
    settings.CENTRAL_LIGADA = False
    with pytest.raises(Indisponivel):
        servicos.encerrar_cobranca(Usuario.objects.get(email="caio@exemplo.test"))
    assert caio.get("/despesas/").status_code == 200


def test_sem_convites_e_sem_bloqueio_local(central, caio, cliente_ana):
    assert cliente_ana.post("/conta/convites/", {"para": "Eva"}).status_code == 404
    assert not Convite.objects.exists()
    alvo = Usuario.objects.get(email="caio@exemplo.test")
    r = cliente_ana.post(f"/conta/convites/{alvo.pk}/bloquear/", follow=True)
    alvo.refresh_from_db()
    assert alvo.is_active, r


def test_quem_administra_nunca_e_bloqueado(central, ana, cliente_ana):
    assert cliente_ana.get("/").status_code == 200
    assert cliente_ana.get("/central/").status_code == 404


def test_uma_conta_com_erro_nao_para_as_outras(central, caio):
    pedir_cadastro(cliente=43, email="duda@exemplo.test")
    outra = criar_usuario("Duda")
    LigacaoCentral.objects.filter(cliente=43).update(conta=outra)
    assert rotina.atualizar_todas() == 1


def test_desligado_as_rotas_nao_existem(ana, cliente_ana):
    for url in ("/central/contas/", "/central/atualizar/"):
        assert Client().post(url).status_code == 404
    assert Client().get("/central/ativar/abc/").status_code == 404
    assert cliente_ana.get("/central/").status_code == 404


def test_aviso_so_antecipa_a_busca(central):
    rotina._acordar.clear()
    assert Client().post("/central/atualizar/").status_code == 202
    assert rotina._acordar.is_set()


def test_configuracao_pela_metade_ou_dupla_nao_abre():
    bom = ("https://central.exemplo.test", "s" * 32)
    assert conferir_central(*bom, cobranca=False)
    assert not conferir_central("", "", cobranca=True)
    for ruim in (("", bom[1]), (bom[0], ""), (bom[0], "curto"), ("http://x.test", bom[1])):
        with pytest.raises(ImproperlyConfigured):
            conferir_central(*ruim, cobranca=False)
    with pytest.raises(ImproperlyConfigured):
        conferir_central(*bom, cobranca=True)
