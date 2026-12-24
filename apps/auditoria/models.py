from django.conf import settings
from django.db import models


class Evento(models.Model):
    """Registro de auditoria. O papel da aplicação não pode alterar nem apagar."""

    momento = models.DateTimeField(auto_now_add=True)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.DO_NOTHING, related_name="+"
    )
    operacao = models.CharField(max_length=60)
    objeto_tipo = models.CharField(max_length=60, blank=True)
    objeto_id = models.CharField(max_length=40, blank=True)
    antes = models.JSONField(null=True)
    depois = models.JSONField(null=True)
    endereco_ip = models.GenericIPAddressField(null=True)
    requisicao = models.CharField(max_length=12, blank=True)

    class Meta:
        db_table = "auditoria_evento"
        ordering = ["-id"]
        indexes = [models.Index(fields=["usuario", "-id"])]
