import pytest
from django.test import Client

from apps.auditoria.models import Evento
from apps.contas.models import CodigoRecuperacao, Usuario
from tests.conftest import SENHA

pytestmark = pytest.mark.django_db
DADOS = {"nome": "Ana", "email": " Ana@Exemplo.test ", "senha": SENHA, "senha_repetida": SENHA}


def cadastrar(**troca):
    cliente = Client()
    return cliente, cliente.post("/conta/cadastrar/", DADOS | troca)


def test_primeiro_cadastro_grava_entra_e_mostra_codigos_uma_vez(settings):
    settings.PASSWORD_HASHERS = ["apps.contas.senhas.Argon2id"]  # parâmetros de produção
    cliente, r = cadastrar()
    usuario = Usuario.objects.get()
    assert usuario.email == "ana@exemplo.test"
    assert usuario.password.startswith("argon2$argon2id$v=19$m=65536,t=3,p=1$")
    codigos = r.context["codigos"]
    assert len(set(codigos)) == 8
    salvos = CodigoRecuperacao.objects.values_list("codigo_hash", flat=True)
    assert not set(codigos) & set(salvos)
    assert cliente.get("/").url == "/saldo/"  # falta informar o saldo inicial
    assert cliente.get("/saldo/").status_code == 200
    assert codigos[0] not in cliente.get("/conta/seguranca/").content.decode()
    assert Evento.objects.filter(operacao="conta.criada", usuario=usuario).exists()


def test_cadastro_fecha_depois_do_primeiro(ana):
    _, r = cadastrar(email="intruso@exemplo.test")
    assert r.status_code == 302
    assert r.url == "/conta/entrar/"
    assert Usuario.objects.count() == 1


@pytest.mark.parametrize(
    ("troca", "campo"),
    [
        ({"senha": "curta", "senha_repetida": "curta"}, "senha"),
        ({"senha": "password1234", "senha_repetida": "password1234"}, "senha"),
        ({"senha": "ana@exemplo.test", "senha_repetida": "ana@exemplo.test"}, "senha"),
        ({"senha": "a1" * 100, "senha_repetida": "a1" * 100}, "senha"),
        ({"senha_repetida": SENHA + "x"}, "senha_repetida"),
        ({"email": "invalido"}, "email"),
        ({"nome": ""}, "nome"),
    ],
)
def test_dados_invalidos_nao_gravam(troca, campo):
    _, r = cadastrar(**troca)
    assert r.context["form"].errors[campo]
    assert not Usuario.objects.exists()


def test_campos_extras_sao_ignorados():
    cadastrar(id="999", is_active="", password="texto")
    usuario = Usuario.objects.get()
    assert usuario.is_active
    assert usuario.pk != 999
    assert usuario.check_password(SENHA)


def test_codigo_de_instalacao_quando_exposto(settings):
    settings.CODIGO_INSTALACAO = "codigo-certo"
    cadastrar(codigo_instalacao="errado")
    assert not Usuario.objects.exists()
    cadastrar(codigo_instalacao="codigo-certo")
    assert Usuario.objects.count() == 1
