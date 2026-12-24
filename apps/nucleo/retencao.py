"""Prazos de guarda. O que venceu é apagado ao abrir o sistema."""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.auditoria.servicos import registrar
from apps.contas.models import LimiteTentativa, Usuario
from apps.importacao.models import LoteImportacao
from apps.nucleo.isolamento import como_usuario

IMPORTACAO_ABANDONADA = timedelta(days=30)
TENTATIVAS = timedelta(days=30)


@transaction.atomic
def limpar_vencidos() -> None:
    agora = timezone.now()
    LimiteTentativa.objects.filter(ultima_falha__lt=agora - TENTATIVAS).delete()
    for conta in Usuario.objects.values_list("pk", flat=True):
        with como_usuario(conta):
            _limpar_importacoes(agora)


def _limpar_importacoes(agora) -> None:
    abandonados = LoteImportacao.objects.exclude(estado=LoteImportacao.Estado.IMPORTADO).filter(
        criado_em__lt=agora - IMPORTACAO_ABANDONADA
    )
    for lote in abandonados.select_for_update():
        registrar("importacao.descartada", usuario=lote.usuario, objeto=lote)
        lote.delete()
