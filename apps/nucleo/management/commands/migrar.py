"""Aplica migrações com o papel dono e concede ao papel da aplicação só o necessário."""

from django.conf import settings
from django.core.management import BaseCommand, call_command
from django.db import connections
from psycopg import sql

# Tabelas em que a aplicação só pode inserir e ler.
SOMENTE_INCLUSAO = (
    "auditoria_evento", "movimento_caixa", "orcamento_versao", "ajuste_guardar",
    "alocacao",
)  # fmt: skip
SOMENTE_LEITURA = ("django_migrations", "django_content_type", "auth_permission")


class Command(BaseCommand):
    help = "Aplica as migrações e atualiza as permissões do banco."

    def handle(self, *args, **options):
        call_command("migrate", database="dono", interactive=False, verbosity=options["verbosity"])
        papel = sql.Identifier(settings.DATABASES["default"]["USER"])
        comandos = [
            sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {}").format(papel),
            sql.SQL(
                "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {}"
            ).format(papel),
            sql.SQL("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {}").format(papel),
        ]
        # Repetido aqui porque uma restauração recria a função aberta a todos os papéis.
        comandos.append(sql.SQL("REVOKE ALL ON FUNCTION public.excluir_conta(bigint) FROM PUBLIC"))
        comandos.append(
            sql.SQL("GRANT EXECUTE ON FUNCTION public.excluir_conta(bigint) TO {}").format(papel)
        )
        restricoes = [(t, "UPDATE, DELETE") for t in SOMENTE_INCLUSAO]
        restricoes += [(t, "INSERT, UPDATE, DELETE") for t in SOMENTE_LEITURA]
        for tabela, acoes in restricoes:
            comandos.append(
                sql.SQL("REVOKE {} ON {} FROM {}").format(
                    sql.SQL(acoes), sql.Identifier(tabela), papel
                )
            )
        with connections["dono"].cursor() as cursor:
            cursor.execute(sql.SQL("; ").join([sql.SQL("BEGIN"), *comandos, sql.SQL("COMMIT")]))
        self.stdout.write("Migrações e permissões aplicadas.")
