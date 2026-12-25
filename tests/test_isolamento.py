import pytest
from django.apps import apps
from django.http import Http404
from django.test import Client
from django.urls import get_resolver, reverse

from apps.contas.models import Sessao, Usuario
from apps.nucleo.dono import obter_do_usuario
from tests.conftest import entrar

pytestmark = pytest.mark.django_db
PUBLICAS = {
    "contas:cadastrar", "contas:entrar", "contas:recuperar",
    "contas:pedir_link", "contas:nova_senha",
    "nucleo:privacidade", "nucleo:termos", "nucleo:saude", "nucleo:robots",
    "nucleo:pronto", "nucleo:versao",
    "nucleo:ajuda", "nucleo:manifesto", "nucleo:servico", "nucleo:sem_conexao",
    "assinaturas:aviso", "central:ativar", "central:cadastrar", "central:atualizar",
    "central:excluir",
}  # fmt: skip


def rotas():
    for grupo in get_resolver().url_patterns:
        for rota in grupo.url_patterns:
            nome = f"{grupo.namespace}:{rota.name}"
            parametros = dict.fromkeys(rota.pattern.converters, 1)
            yield nome, reverse(nome, kwargs=parametros)


@pytest.mark.parametrize("metodo", ["get", "post"])
def test_toda_rota_nao_publica_exige_login(ana, metodo):
    privadas = [(n, u) for n, u in rotas() if n not in PUBLICAS]
    assert len(privadas) >= 6
    for nome, url in privadas:
        r = getattr(Client(), metodo)(url)
        assert r.status_code == 302, nome
        assert r.url.startswith("/conta/entrar/"), nome


def test_nao_encerra_acesso_de_outra_pessoa(cliente_ana, bruno):
    entrar(email="bruno@exemplo.test")
    alvo = Sessao.objects.get(usuario=bruno)
    assert cliente_ana.post(f"/conta/seguranca/acessos/{alvo.pk}/encerrar/").status_code == 404
    assert Sessao.objects.filter(pk=alvo.pk).exists()


def test_encerra_o_proprio_outro_acesso(cliente_ana, ana):
    outro, _ = entrar()
    alvo = Sessao.objects.filter(usuario=ana).order_by("-criada_em").first()
    assert cliente_ana.post(f"/conta/seguranca/acessos/{alvo.pk}/encerrar/").status_code == 302
    assert outro.get("/").status_code == 302
    assert cliente_ana.get("/").status_code == 200


def test_pagina_de_seguranca_so_mostra_dados_proprios(cliente_ana, ana, bruno):
    entrar(email="bruno@exemplo.test")
    r = cliente_ana.get("/conta/seguranca/")
    assert {a.usuario_id for a in r.context["acessos"]} == {ana.pk}
    assert {e.usuario_id for e in r.context["eventos"]} == {ana.pk}


def test_consulta_de_outro_dono_parece_inexistente(ana, bruno):
    entrar(email="bruno@exemplo.test")
    alvo = Sessao.objects.get(usuario=bruno)
    assert obter_do_usuario(Sessao, bruno, pk=alvo.pk) == alvo
    with pytest.raises(Http404):
        obter_do_usuario(Sessao, ana, pk=alvo.pk)


def test_toda_tabela_tem_dono_ou_excecao_conhecida():
    """Falha se um módulo novo criar tabela sem usuário."""
    sem_dono = {"LimiteTentativa", "Convite", "LigacaoCentral", "PedidoCentral"}
    nossos = [c for c in apps.get_app_configs() if c.name.startswith("apps.")]
    assert len(nossos) >= 9
    for config in nossos:
        for modelo in config.get_models():
            campos = {c.name for c in modelo._meta.get_fields()}
            assert modelo is Usuario or "usuario" in campos or modelo.__name__ in sem_dono
