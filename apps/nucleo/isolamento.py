"""Diz ao banco de quem é o pedido. Ele recusa os registros de qualquer outra conta.

É a segunda barreira: as consultas já filtram pelo dono, e o banco repete a conferência em cada
tabela com `usuario_id`. Sem conta definida, nenhum registro aparece.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from django.db import DatabaseError, connection, transaction

_atual: ContextVar[int | None] = ContextVar("conta_atual", default=None)


def _definir(pk: int | None) -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT set_config('fin.usuario', %s, false)", [str(pk or "")])
    _atual.set(pk)


@contextmanager
def como_usuario(pk: int | None) -> Iterator[None]:
    """Para o que roda fora de um pedido com acesso aberto. None: só eventos sem conta."""
    anterior = _atual.get()
    if pk == anterior:
        yield
        return
    try:
        with transaction.atomic():
            _definir(pk)
            yield
            _definir(anterior)
    finally:
        # Em caso de erro, desfazer a transação já devolveu o valor anterior no banco.
        _atual.set(anterior)


class IsolamentoEntreContas:
    """Vem logo depois da autenticação. Define a conta em todo pedido, inclusive nos sem acesso:
    a conexão é reaproveitada, e nada do pedido anterior pode valer para o seguinte."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        _definir(request.user.pk)
        try:
            return self.get_response(request)
        finally:
            try:
                _definir(None)
            except DatabaseError:
                _atual.set(None)
                connection.close()
