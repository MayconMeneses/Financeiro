from datetime import date, timedelta

import pytest
from django.conf import settings
from django.core.management import call_command
from django.db import connections, transaction
from django.test import Client
from psycopg import sql

from apps.caixa.servicos import configurar
from apps.contas.models import Usuario
from apps.nucleo.tempo import hoje
from scripts.banco import BANCOS_DE_TESTE
from tests.central_apoio import central  # noqa: F401 - disponível para todos os testes
from tests.isolamento_apoio import criar_regra_de_teste
from tests.mercadopago_apoio import mp  # noqa: F401 - disponível para todos os testes

pytest_plugins = ["tests.navegador", "tests.copias_apoio"]
SENHA = "girassol amarelo 47 na janela"


def _tabelas() -> str:
    with connections["dono"].cursor() as c:
        c.execute("SELECT string_agg(quote_ident(tablename), ', ') FROM pg_tables "
                  "WHERE schemaname = 'public'")  # fmt: skip
        return c.fetchone()[0]


@pytest.fixture(scope="session")
def django_db_setup(django_db_blocker):
    """Recria as tabelas pelas migrações reais, só no banco de teste."""
    for conexao in settings.DATABASES.values():
        assert conexao["NAME"] in BANCOS_DE_TESTE
    with django_db_blocker.unblock():
        if tabelas := _tabelas():
            with connections["dono"].cursor() as c:
                c.execute(f"DROP TABLE {tabelas} CASCADE")
        call_command("migrar", verbosity=0)
        criar_regra_de_teste()
        yield
        connections.close_all()


@pytest.fixture
def banco_real(django_db_setup, django_db_blocker):
    """Gravações confirmadas de verdade, para testes com várias conexões ao mesmo tempo."""
    with django_db_blocker.unblock():
        yield
        # TRUNCATE recriaria um arquivo por tabela e índice a cada teste, e a gravação de
        # milhares deles travava o disco. Os vínculos só são conferidos no fim da transação.
        with transaction.atomic("dono"), connections["dono"].cursor() as c:
            c.execute(
                "SELECT tablename FROM pg_tables "
                "WHERE schemaname = 'public' AND tablename NOT LIKE ALL (ARRAY['django%', 'auth%'])"
            )
            for (tabela,) in c.fetchall():
                c.execute(sql.SQL("DELETE FROM {}").format(sql.Identifier(tabela)))
        connections.close_all()


def criar_usuario(nome: str, saldo: int = 50_000):
    """Usuário com saldo inicial de R$ 500,00 informado há 90 dias."""
    primeiro = not Usuario.objects.exists()
    usuario = Usuario.objects.criar(
        f"{nome.lower()}@exemplo.test", nome, SENHA, administrador=primeiro
    )
    dados = {
        "saldo_inicial": saldo,
        "data_inicial": hoje() - timedelta(days=90),
        "renda_referencia": 250_000,
        "meta_guardar": 5_000,
        "percentual_guardar": 50,
    }
    configurar(usuario, dados, "127.0.0.1")
    return usuario


@pytest.fixture
def relogio(monkeypatch):
    """Data fixa em todos os módulos que olham o dia de hoje."""
    alvos = [
        "apps.cartoes.consultas", "apps.cartoes.servicos.faturas",
        "apps.cartoes.servicos.compras", "apps.cartoes.servicos.antecipacao",
        "apps.painel.resumo", "apps.painel.tela", "apps.recorrencias.servicos",
        "apps.despesas.models", "tests.apoio", "apps.cartoes.forms", "apps.planejamento.servicos",
        "apps.planejamento.consultas", "apps.orcamento.servicos", "apps.alertas.consultas",
        "apps.nucleo.acoes", "apps.orcamento.views", "apps.nucleo.campos",
        "apps.reservas.consultas", "apps.reservas.servicos", "apps.sobras.servicos",
        "apps.planejamento.projecao", "apps.relatorios.filtros", "apps.relatorios.views",
        "apps.importacao.faturas",
        "apps.relatorios.fontes.cartoes", "apps.relatorios.fontes.evolucao",
    ]  # fmt: skip

    def definir(dia: date):
        for alvo in alvos:
            monkeypatch.setattr(f"{alvo}.hoje", lambda: dia)

    definir(date(2026, 12, 23))
    return definir


@pytest.fixture
def ana(db):
    return criar_usuario("Ana")


@pytest.fixture
def bruno(db):
    return criar_usuario("Bruno")


def entrar(email="ana@exemplo.test", senha=SENHA, cliente=None, **extra):
    cliente = cliente or Client()
    resposta = cliente.post("/conta/entrar/", {"email": email, "senha": senha, **extra})
    return cliente, resposta


@pytest.fixture
def cliente_ana(ana):
    return entrar()[0]
