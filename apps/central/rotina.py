"""Busca a situação de cada cliente no painel central, de tempo em tempo ou quando ele avisa."""

import logging
from threading import Event
from time import sleep

from django.db import close_old_connections, connection

from apps.assinaturas.mercadopago import Indisponivel
from apps.central import servicos
from apps.central.models import LigacaoCentral

registro = logging.getLogger(__name__)
INTERVALO = 300
PAUSA = 10  # o aviso é público: por mais que se repita, a busca respeita este mínimo
_acordar = Event()


def antecipar() -> None:
    _acordar.set()


def atualizar_todas() -> int:
    """Uma falha em uma conta não impede as outras. Devolve quantas falharam."""
    falhas = 0
    for ligacao in LigacaoCentral.objects.filter(conta__isnull=False).order_by("pk"):
        try:
            servicos.atualizar(ligacao)
        except Exception as erro:  # a conta pode ter sido excluída no meio, por exemplo
            falhas += 1
            motivo = str(erro) if isinstance(erro, Indisponivel) else type(erro).__name__
            registro.error("Plano não atualizado, cliente %s: %s", ligacao.cliente, motivo)
    return falhas


def atualizar_sempre() -> None:
    while True:
        _acordar.clear()
        close_old_connections()
        try:
            atualizar_todas()
        except Exception as erro:  # sem isto, a busca pararia até o próximo reinício
            registro.error("Atualização dos planos interrompida: %s", type(erro).__name__)
        finally:
            connection.close()
        sleep(PAUSA)
        _acordar.wait(INTERVALO)
