from django.db import transaction

from apps.alertas.models import PreferenciaAlertas
from apps.auditoria.servicos import registrar


@transaction.atomic
def configurar(usuario, dados: dict, ip: str) -> None:
    gravada, _ = PreferenciaAlertas.objects.update_or_create(usuario=usuario, defaults=dados)
    registrar("alertas.alterados", usuario=usuario, objeto=gravada, depois=dados, ip=ip)
