import pytest
from django.core.management import CommandError, call_command
from django.test import Client

from apps.contas.models import CodigoRecuperacao, Sessao
from apps.contas.servicos import gerar_codigos
from tests.conftest import SENHA, entrar

pytestmark = pytest.mark.django_db
NOVA = "outra frase bem comprida 91"


def recuperar(codigo, email="ana@exemplo.test", senha=NOVA):
    dados = {"email": email, "codigo": codigo, "senha": senha, "senha_repetida": senha}
    return Client().post("/conta/recuperar/", dados)


def test_troca_a_senha_uma_unica_vez_e_encerra_acessos(cliente_ana, ana):
    codigos = gerar_codigos(ana, "127.0.0.1")
    r = recuperar(codigos[0].lower().replace("-", " "))
    assert r.status_code == 302
    assert not Sessao.objects.filter(usuario=ana).exists()
    assert cliente_ana.get("/").status_code == 302
    assert entrar(senha=SENHA)[1].status_code == 200
    assert entrar(senha=NOVA)[1].status_code == 302
    assert recuperar(codigos[0]).status_code == 200
    assert recuperar(codigos[1]).status_code == 302


def test_senha_fraca_nao_gasta_o_codigo(ana):
    codigo = gerar_codigos(ana, "127.0.0.1")[0]
    assert recuperar(codigo, senha="curta").context["form"].errors["senha"]
    assert not CodigoRecuperacao.objects.filter(usado_em__isnull=False).exists()


def test_codigo_de_outra_pessoa_nao_serve(ana, bruno):
    codigo = gerar_codigos(bruno, "127.0.0.1")[0]
    assert recuperar(codigo).status_code == 200
    ana.refresh_from_db()
    assert ana.check_password(SENHA)


def test_limita_tentativas(ana):
    assert [recuperar("XXXX").status_code for _ in range(6)] == [200] * 5 + [429]


def test_novos_codigos_exigem_senha_e_cancelam_os_antigos(cliente_ana, ana):
    antigo = gerar_codigos(ana, "127.0.0.1")[0]
    url = "/conta/seguranca/codigos/"
    assert cliente_ana.post(url, {"codigos-senha_atual": "x"}).status_code == 422
    r = cliente_ana.post(url, {"codigos-senha_atual": SENHA})
    assert len(r.context["codigos"]) == 8
    assert recuperar(antigo).status_code == 200


def test_redefinicao_pelo_terminal(cliente_ana, ana, monkeypatch):
    respostas = iter(["curta", "curta", NOVA, "diferente", NOVA, NOVA])
    monkeypatch.setattr("getpass.getpass", lambda *_: next(respostas))
    for erro in ("curta", "não são iguais"):
        with pytest.raises(CommandError, match=erro):
            call_command("redefinir_senha", "ana@exemplo.test")
    assert cliente_ana.get("/").status_code == 200
    call_command("redefinir_senha", "ana@exemplo.test")
    assert cliente_ana.get("/").status_code == 302
    assert entrar(senha=NOVA)[1].status_code == 302
