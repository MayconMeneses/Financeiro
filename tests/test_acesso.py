from datetime import timedelta

import pytest
from django.contrib.sessions.backends.base import UpdateError
from django.test import Client
from django.utils import timezone

from apps.auditoria.models import Evento
from apps.contas.limites import ESPERA_MAXIMA, espera
from apps.contas.models import LimiteTentativa, Sessao
from tests.conftest import SENHA, entrar

pytestmark = pytest.mark.django_db


def test_entra_e_registra(ana):
    cliente, r = entrar(email="ANA@exemplo.test")
    assert (r.status_code, r.url) == (302, "/")
    assert cliente.get("/").status_code == 200
    assert Evento.objects.filter(operacao="acesso.entrou", usuario=ana).count() == 1


def test_erro_igual_para_senha_errada_e_conta_inexistente(ana):
    textos = []
    for email in ("ana@exemplo.test", "ninguem@exemplo.test"):
        _, r = entrar(email=email, senha="errada")
        textos.append(r.context["form"].non_field_errors())
    assert textos[0] == textos[1] == ["E-mail ou senha incorretos."]
    assert Evento.objects.filter(operacao="acesso.falhou").count() == 2


def test_bloqueia_ate_a_senha_certa_e_depois_libera(ana):
    for _ in range(5):
        assert entrar(senha="errada")[1].status_code == 200
    r = entrar()[1]
    assert r.status_code == 429
    assert "Aguarde 1 minuto e" in r.content.decode()
    LimiteTentativa.objects.update(bloqueado_ate=timezone.now() - timedelta(seconds=1))
    assert entrar()[1].status_code == 302
    assert not LimiteTentativa.objects.filter(falhas__gt=5).exists()


def test_limite_por_endereco_vale_para_contas_diferentes(ana):
    for n in range(20):
        entrar(email=f"x{n}@exemplo.test", senha="errada")
    assert entrar()[1].status_code == 429


def test_espera_dobra_e_tem_teto():
    assert [espera(n, 5).total_seconds() / 60 for n in (4, 5, 6, 7)] == [0, 1, 2, 4]
    assert espera(500, 5) == ESPERA_MAXIMA


@pytest.mark.parametrize("destino", ["https://golpe.test/", "//golpe.test", "javascript:alert(1)"])
def test_nao_redireciona_para_fora(ana, destino):
    assert entrar(next=destino)[1].url == "/"


def test_redireciona_para_pagina_interna(ana):
    assert entrar(next="/conta/seguranca/")[1].url == "/conta/seguranca/"


def test_cookie_protegido_e_chave_fora_do_banco(cliente_ana):
    cookie = cliente_ana.cookies["fin_sessao_teste"]
    assert cookie["httponly"]
    assert cookie["samesite"] == "Lax"
    sessao = Sessao.objects.get()
    assert cookie.value not in (sessao.chave_hash, sessao.dados)
    # Quem copiar o hash do banco não consegue entrar.
    ladrao = Client()
    ladrao.cookies["fin_sessao_teste"] = sessao.chave_hash
    assert ladrao.get("/").status_code == 302


def test_chave_plantada_nao_e_aproveitada(ana):
    cliente = Client()
    cliente.cookies["fin_sessao_teste"] = "a" * 32
    entrar(cliente=cliente)
    assert cliente.cookies["fin_sessao_teste"].value != "a" * 32


@pytest.mark.parametrize(
    "mudanca",
    [
        {"ultima_atividade": timedelta(minutes=-31)},
        {"expira_em": timedelta(seconds=-1)},
    ],
)
def test_sessao_expira(cliente_ana, mudanca):
    Sessao.objects.update(**{k: timezone.now() + v for k, v in mudanca.items()})
    assert cliente_ana.get("/").status_code == 302


def test_uso_renova_a_atividade_mas_nao_o_prazo_total(cliente_ana):
    antes = timezone.now() - timedelta(minutes=20)
    Sessao.objects.update(ultima_atividade=antes)
    prazo = Sessao.objects.get().expira_em
    cliente_ana.get("/")
    sessao = Sessao.objects.get()
    assert sessao.ultima_atividade > antes + timedelta(minutes=19)
    assert sessao.expira_em == prazo


def test_sair_encerra_no_servidor(cliente_ana):
    chave = cliente_ana.cookies["fin_sessao_teste"].value
    assert cliente_ana.get("/conta/sair/").status_code == 405
    cliente_ana.post("/conta/sair/")
    assert not Sessao.objects.exists()
    copia = Client()
    copia.cookies["fin_sessao_teste"] = chave
    assert copia.get("/").status_code == 302


def test_sessao_encerrada_nao_e_recriada(cliente_ana):
    """Um pedido em andamento já leu a sessão quando ela é encerrada em outro aparelho."""
    sessao = cliente_ana.session
    assert sessao["_auth_user_id"]
    Sessao.objects.all().delete()
    sessao["x"] = 1
    with pytest.raises(UpdateError):
        sessao.save()
    assert not Sessao.objects.exists()


def test_trocar_senha_encerra_os_outros_e_mantem_este(cliente_ana, ana):
    outro, _ = entrar()
    nova = "outra frase bem comprida 91"
    dados = {"trocar-senha_atual": SENHA, "trocar-senha": nova, "trocar-senha_repetida": nova}
    assert cliente_ana.post("/conta/seguranca/senha/", dados).status_code == 302
    assert cliente_ana.get("/").status_code == 200
    assert outro.get("/").status_code == 302
    assert entrar(senha=nova)[1].status_code == 302


def test_trocar_senha_exige_a_atual_e_limita_tentativas(cliente_ana, ana):
    nova = "outra frase bem comprida 91"
    dados = {"trocar-senha_atual": "x", "trocar-senha": nova, "trocar-senha_repetida": nova}
    codigos = [cliente_ana.post("/conta/seguranca/senha/", dados).status_code for _ in range(6)]
    assert codigos == [422] * 5 + [429]
    ana.refresh_from_db()
    assert ana.check_password(SENHA)


def test_errar_a_senha_nova_nao_bloqueia(cliente_ana):
    dados = {"trocar-senha_atual": SENHA, "trocar-senha": "x", "trocar-senha_repetida": "x"}
    codigos = {cliente_ana.post("/conta/seguranca/senha/", dados).status_code for _ in range(7)}
    assert codigos == {422}
    assert not Evento.objects.filter(operacao="conta.confirmacao_falhou").exists()


def test_auditoria_registra_o_inicio_da_espera_uma_vez(cliente_ana, ana):
    for _ in range(8):
        entrar(senha="errada")
    eventos = Evento.objects.filter(usuario=ana)
    assert eventos.filter(operacao="acesso.falhou").count() == 5
    assert eventos.filter(operacao="acesso.bloqueado").count() == 1
    cliente_ana.post("/conta/seguranca/codigos/", {"codigos-senha_atual": "x"})
    assert eventos.filter(operacao="conta.confirmacao_falhou").count() == 1
