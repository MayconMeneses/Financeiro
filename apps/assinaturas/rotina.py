"""Confere os pagamentos de tempo em tempo, para um aviso perdido não bloquear quem pagou."""

import logging
from time import sleep

from django.conf import settings
from django.db import close_old_connections, connection

from apps.assinaturas import mercadopago, servicos
from apps.assinaturas.models import Assinatura
from apps.contas.models import Usuario
from apps.nucleo.isolamento import como_usuario

registro = logging.getLogger(__name__)
INTERVALO = 3600


def _texto(erro: Exception) -> str:
    """Só os nossos erros têm texto seguro para o registro. Dos outros, fica o tipo."""
    return str(erro) if isinstance(erro, mercadopago.Indisponivel) else type(erro).__name__


def conferir_todas() -> int:
    """Uma falha em uma conta não impede as outras. Devolve quantas falharam."""
    falhas = 0
    for usuario in Usuario.objects.filter(administrador=False).order_by("pk"):
        try:
            with como_usuario(usuario.pk):
                pediu = Assinatura.objects.filter(usuario=usuario, pedido_em__isnull=False).exists()
            if pediu:
                servicos.conferir(usuario)
        except Exception as erro:  # a conta pode ter sido excluída no meio, por exemplo
            falhas += 1
            registro.error("Assinatura não conferida, conta %s: %s", usuario.pk, _texto(erro))
    return falhas


def conferir_sempre() -> None:
    while settings.COBRANCA_LIGADA:
        sleep(INTERVALO)
        close_old_connections()
        try:
            conferir_todas()
        except Exception as erro:  # sem isto, a conferência pararia até o próximo reinício
            registro.error("Conferência de assinaturas interrompida: %s", type(erro).__name__)
        finally:
            connection.close()
