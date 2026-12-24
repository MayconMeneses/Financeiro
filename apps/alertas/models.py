from django.db import models
from django.db.models import Q

from apps.nucleo.dono import RegistroDoUsuario


class PreferenciaAlertas(RegistroDoUsuario):
    """Os alertas são calculados na hora. Só as escolhas ficam gravadas."""

    desligados = models.JSONField(default=list)
    antecedencia = models.PositiveSmallIntegerField(default=7)
    percentual_orcamento = models.PositiveSmallIntegerField(default=80)
    percentual_renda = models.PositiveSmallIntegerField(default=30)

    class Meta:
        db_table = "preferencia_alertas"
        constraints = [
            models.UniqueConstraint(fields=["usuario"], name="preferencia_alertas_unica"),
            models.CheckConstraint(
                condition=Q(
                    antecedencia__lte=30, percentual_orcamento__range=(1, 100),
                    percentual_renda__range=(1, 100),
                ),
                name="preferencia_alertas_coerente",
            ),
        ]  # fmt: skip
