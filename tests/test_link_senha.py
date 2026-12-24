"""Link de nova senha: chega só ao dono, vale pouco, uma vez, e não revela quem tem conta."""

import re
from datetime import timedelta

import pytest
from django.core import mail
from django.test import Client
from django.utils import timezone

from apps.auditoria.models import Evento
from apps.contas import link_senha
from apps.contas.models import Sessao
from apps.contas.servicos import gerar_codigos
from tests.conftest import SENHA, entrar

pytestmark = pytest.mark.django_db
NOVA = "outra frase bem comprida 91"
PEDIR = "/conta/recuperar/email/"


@pytest.fixture(autouse=True)
def envio(settings, monkeypatch):
    """Ligado e na mesma linha de execução, para o teste enxergar a mensagem."""
    settings.EMAIL_LIGADO = True
    settings.DEFAULT_FROM_EMAIL = "nao-responda@exemplo.test"

    class Direto:
        def __init__(self, target, args, daemon):
            self.start = lambda: target(*args)

    monkeypatch.setattr(link_senha.threading, "Thread", Direto)


def pedir(email="ana@exemplo.test", **extra):
    return Client().post(PEDIR, {"email": email}, **extra)


def link():
    return re.search(r"https?://[^/]+(/\S+)", mail.outbox[-1].body)[1]


def usar(url, senha=NOVA):
    return Client().post(url, {"senha": senha, "senha_repetida": senha})


def test_troca_a_senha_uma_vez_e_encerra_acessos(cliente_ana, ana):
    pedir("  ANA@exemplo.test ")
    assert mail.outbox[0].to == [ana.email]
    url = link()
    assert Client().get(url).status_code == 200  # abrir não gasta o link
    assert usar(url).status_code == 302
    assert not Sessao.objects.filter(usuario=ana).exists()
    assert cliente_ana.get("/").status_code == 302
    assert entrar(senha=SENHA)[1].status_code == 200
    assert usar(url, "mais uma frase longa 55").status_code == 404
    assert entrar(senha=NOVA)[1].status_code == 302
    assert Evento.objects.filter(operacao="conta.senha_recuperada_email").count() == 1


def test_resposta_igual_com_e_sem_conta(ana):
    com, sem = pedir(), pedir("ninguem@exemplo.test")
    assert (com.status_code, com.content) == (sem.status_code, sem.content)
    assert len(mail.outbox) == 1


def test_vence_em_30_minutos(ana, monkeypatch):
    pedir()
    gerador = link_senha.default_token_generator
    agora = gerador._now()
    monkeypatch.setattr(gerador, "_now", lambda: agora + timedelta(minutes=29))
    assert Client().get(link()).status_code == 200
    monkeypatch.setattr(gerador, "_now", lambda: agora + timedelta(minutes=31))
    assert Client().get(link()).status_code == 404
    assert usar(link()).status_code == 404


def test_link_de_uma_conta_nao_serve_em_outra_nem_alterado(ana, bruno):
    pedir()
    url = link()
    for falso in (url.replace(f"/{ana.pk}/", f"/{bruno.pk}/"), url[:-3] + "xx/"):
        assert usar(falso).status_code == 404
    bruno.refresh_from_db()
    assert bruno.check_password(SENHA)


def test_entrar_ou_trocar_a_senha_invalida_o_link(ana):
    pedir()
    ana.last_login = timezone.now()
    ana.save(update_fields=["last_login"])
    assert usar(link()).status_code == 404


def test_conta_bloqueada_nao_recebe_nem_usa(ana):
    pedir()
    ana.is_active = False
    ana.save(update_fields=["is_active"])
    assert usar(link()).status_code == 404
    pedir()
    assert len(mail.outbox) == 1


def test_senha_fraca_nao_gasta_o_link(ana):
    pedir()
    assert usar(link(), "curta").context["form"].errors["senha"]
    assert usar(link()).status_code == 302


def test_limite_de_pedidos_nao_impede_a_entrada(ana):
    assert [pedir().status_code for _ in range(6)] == [200] * 5 + [429]
    assert entrar()[1].status_code == 302


def test_nao_aceita_endereco_forjado(ana):
    assert pedir(HTTP_HOST="malicioso.test").status_code == 400
    assert not mail.outbox


def test_falha_no_envio_nao_aparece_nem_registra_o_endereco(ana, monkeypatch, caplog):
    def falhar(_):
        raise OSError("recusado: ana@exemplo.test")

    monkeypatch.setattr(link_senha.EmailMessage, "send", falhar)
    assert pedir().status_code == 200
    assert "OSError" in caplog.text
    assert "ana@" not in caplog.text


def test_sem_configuracao_so_existem_os_codigos(ana, settings):
    settings.EMAIL_LIGADO = False
    assert pedir().status_code == 404
    assert PEDIR not in Client().get("/conta/entrar/").content.decode()
    assert "não envia dados a terceiros" in Client().get("/privacidade/").content.decode()


def test_ligado_aparece_na_entrada_e_na_privacidade(ana):
    assert PEDIR in Client().get("/conta/entrar/").content.decode()
    assert "serviço de envio" in Client().get("/privacidade/").content.decode()


def test_funciona_no_navegador_que_ainda_esta_com_acesso_aberto(cliente_ana, ana):
    pedir()
    r = cliente_ana.post(link(), {"senha": NOVA, "senha_repetida": NOVA}, follow=True)
    assert r.redirect_chain[0] == ("/conta/entrar/", 302)
    assert r.status_code == 200
    assert "Senha alterada" in r.content.decode()


def test_codigo_funciona_no_navegador_que_ainda_esta_com_acesso_aberto(cliente_ana, ana):
    codigo = gerar_codigos(ana, "127.0.0.1")[0]
    dados = {"email": ana.email, "codigo": codigo, "senha": NOVA, "senha_repetida": NOVA}
    r = cliente_ana.post("/conta/recuperar/", dados, follow=True)
    assert r.redirect_chain[0] == ("/conta/entrar/", 302)
    assert "Senha alterada" in r.content.decode()
