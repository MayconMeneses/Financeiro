"""O papel usado pela aplicação não pode administrar o banco nem mexer na auditoria."""

import pytest
from django.db import connection, transaction
from django.db.utils import ProgrammingError

from apps.auditoria.servicos import registrar

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "comando",
    [
        "UPDATE auditoria_evento SET operacao = 'x'",
        "DELETE FROM auditoria_evento",
        "TRUNCATE auditoria_evento",
        "UPDATE movimento_caixa SET valor = 1",
        "DELETE FROM movimento_caixa",
        "DROP TABLE auditoria_evento",
        "CREATE TABLE invasora (id int)",
        "ALTER TABLE usuario ADD COLUMN x int",
        "DELETE FROM django_migrations",
        "CREATE ROLE invasor",
    ],
)
def test_aplicacao_nao_tem_permissao(comando):
    registrar("teste")
    with (
        pytest.raises(ProgrammingError, match="permiss|permission|must be owner|dono"),
        transaction.atomic(),
        connection.cursor() as c,
    ):
        c.execute(comando)


def test_testes_usam_o_papel_restrito():
    with connection.cursor() as c:
        c.execute("SELECT current_user, rolsuper FROM pg_roles WHERE rolname = current_user")
        assert c.fetchone() == ("fin_app_teste", False)


def test_auditoria_recusa_campo_sigiloso():
    with pytest.raises(ValueError, match="sigiloso"):
        registrar("teste", depois={"nova_senha": "x"})
