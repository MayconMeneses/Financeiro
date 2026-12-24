"""Deixa os testes prepararem dados de várias contas sem afrouxar o sistema.

Uma regra extra, criada só no banco de teste, libera tudo fora de um pedido. Durante um pedido ela
é desligada: as telas rodam com as mesmas regras do banco real.
"""

import threading
from contextlib import contextmanager

from django.core.signals import request_finished, request_started
from django.db import DatabaseError, connection, connections
from django.db.backends.signals import connection_created
from psycopg import sql

from apps.nucleo.management.commands.migrar import tabelas_com_dono

_linha = threading.local()


def criar_regra_de_teste() -> None:
    livre = "(current_setting('fin.teste', true) = 'sim')"
    with connections["dono"].cursor() as c:
        for tabela in tabelas_com_dono(c):
            nome = sql.Identifier(tabela)
            c.execute(sql.SQL("DROP POLICY IF EXISTS teste_livre ON {}").format(nome))
            c.execute(
                sql.SQL(f"CREATE POLICY teste_livre ON {{}} USING {livre} WITH CHECK {livre}")
                .format(nome)
            )  # fmt: skip


def _liberar(sim: bool) -> None:
    if connection.connection is None:
        return
    try:
        with connection.cursor() as c:
            c.execute("SELECT set_config('fin.teste', %s, false)", ["sim" if sim else ""])
    except DatabaseError:
        pass  # transação já desfeita pelo próprio teste


@contextmanager
def regras_reais():
    """Para testar serviços e SQL direto como em produção."""
    _liberar(False)
    try:
        yield
    finally:
        _liberar(True)


def _comecou(**_):
    _linha.em_pedido = True
    _liberar(False)


def _terminou(**_):
    _linha.em_pedido = False
    _liberar(True)


def _conectou(connection, **_):
    if connection.alias == "default" and not getattr(_linha, "em_pedido", False):
        _liberar(True)


request_started.connect(_comecou, dispatch_uid="teste-comecou")
request_finished.connect(_terminou, dispatch_uid="teste-terminou")
connection_created.connect(_conectou, dispatch_uid="teste-conectou")
