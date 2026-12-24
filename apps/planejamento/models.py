from django.db import models
from django.db.models import Q

from apps.nucleo.dono import RegistroDoUsuario


class PlanoGuardar(RegistroDoUsuario):
    """Valor planejado para guardar no mês. Não movimenta dinheiro."""

    mes = models.DateField()
    valor = models.BigIntegerField(default=0)
    automatico = models.BooleanField(default=True)

    class Meta:
        db_table = "plano_guardar"
        constraints = [
            models.UniqueConstraint(fields=["usuario", "mes"], name="plano_unico"),
            models.CheckConstraint(condition=Q(valor__gte=0), name="plano_nao_negativo"),
        ]


class AjusteGuardar(RegistroDoUsuario):
    """Histórico do plano. Só inclusão."""

    class Motivo(models.TextChoices):
        AUTOMATICO = "automatico", "Ajuste automático"
        RECALCULADO = "recalculado", "Recalculado por você"
        DESFEITO = "desfeito", "Ajuste desfeito por você"

    plano = models.ForeignKey(PlanoGuardar, on_delete=models.PROTECT, related_name="ajustes")
    anterior = models.BigIntegerField()
    novo = models.BigIntegerField()
    sobra = models.BigIntegerField()  # sobra depois das contas naquele momento
    motivo = models.CharField(max_length=15, choices=Motivo)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ajuste_guardar"
        ordering = ["-id"]
