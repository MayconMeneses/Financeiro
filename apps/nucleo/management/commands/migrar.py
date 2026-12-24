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
# Consultadas antes de haver acesso, para reconhecer quem está entrando.
SEM_ISOLAMENTO = ("sessao",)
FUNCOES = ("excluir_conta(bigint)", "ultimo_evento()")
CONTA = "(SELECT nullif(current_setting('fin.usuario', true), '')::bigint)"
SOMENTE_LEITURA = ("django_migrations", "django_content_type", "auth_permission")


def tabelas_com_dono(cursor) -> list[str]:
    cursor.execute(
        "SELECT table_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND column_name = 'usuario_id' ORDER BY 1"
    )
    return [nome for (nome,) in cursor.fetchall() if nome not in SEM_ISOLAMENTO]


def _isolar(tabelas: list[str]) -> list[sql.Composable]:
    """O banco recusa ler ou gravar registros de outra conta. Vale também para tabelas novas."""
    comandos: list[sql.Composable] = []
    for nome in tabelas:
        tabela = sql.Identifier(nome)
        # Eventos sem conta, como um e-mail desconhecido, só existem fora de qualquer acesso.
        igual = "IS NOT DISTINCT FROM" if nome == "auditoria_evento" else "="
        regra = sql.SQL(f"(usuario_id {igual} {CONTA})")  # noqa: S608 - textos fixos daqui
        comandos += [
            sql.SQL("ALTER TABLE {} ENABLE ROW LEVEL SECURITY").format(tabela),
            sql.SQL("DROP POLICY IF EXISTS so_do_dono ON {}").format(tabela),
            sql.SQL("CREATE POLICY so_do_dono ON {} USING {} WITH CHECK {}").format(
                tabela, regra, regra
            ),
        ]
    return comandos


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
        # Repetido aqui porque uma restauração recria as funções abertas a todos os papéis.
        for funcao in map(sql.SQL, FUNCOES):
            comandos.append(sql.SQL("REVOKE ALL ON FUNCTION public.{} FROM PUBLIC").format(funcao))
            comandos.append(
                sql.SQL("GRANT EXECUTE ON FUNCTION public.{} TO {}").format(funcao, papel)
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
            comandos += _isolar(tabelas_com_dono(cursor))
            cursor.execute(sql.SQL("; ").join([sql.SQL("BEGIN"), *comandos, sql.SQL("COMMIT")]))
        self.stdout.write("Migrações e permissões aplicadas.")
