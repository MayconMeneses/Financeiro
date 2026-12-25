"""Confere os pagamentos de tempo em tempo, para um aviso perdido não bloquear quem pagou."""

import logging
from time import sleep

from django.conf import settings
from django.db import DatabaseError, close_old_connections, connection

from apps.assinaturas import mercadopago, servicos
from apps.assinaturas.models import Assinatura
from apps.caixa.servicos import OperacaoInvalida
from apps.contas.models import Usuario
from apps.nucleo.isolamento import como_usuario

registro = logging.getLogger(__name__)
INTERVALO = 3600


def conferir_todas() -> int:
    """Uma falha em uma conta não impede as outras. Devolve quantas falharam."""
    falhas = 0
    for usuario in Usuario.objects.filter(administrador=False).order_by("pk"):
        with como_usuario(usuario.pk):
            pediu = Assinatura.objects.filter(usuario=usuario, pedido_em__isnull=False).exists()
        if not pediu:
            continue
        try:
            servicos.conferir(usuario)
        except (mercadopago.Indisponivel, OperacaoInvalida) as erro:
            falhas += 1
            registro.error("Assinatura não conferida, conta %s: %s", usuario.pk, erro)
    return falhas


def conferir_sempre() -> None:
    while settings.COBRANCA_LIGADA:
        sleep(INTERVALO)
        close_old_connections()
        try:
            conferir_todas()
        except DatabaseError as erro:
            registro.error("Conferência de assinaturas interrompida: %s", type(erro).__name__)
        finally:
            connection.close()
