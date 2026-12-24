from django.db import connection, transaction

from apps.auditoria.servicos import registrar
from apps.contas.limites import esquecer


@transaction.atomic
def excluir_conta(usuario) -> None:
    """Apaga tudo da conta. Da auditoria resta só o registro sem identificação."""
    esquecer(usuario.email, f"confirmar:{usuario.pk}")
    with connection.cursor() as cursor:
        cursor.execute("SELECT excluir_conta(%s)", [usuario.pk])
    registrar("conta.excluida")
