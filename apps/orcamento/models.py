from django.db import models
from django.db.models import Q

from apps.categorias.models import Categoria
from apps.nucleo.dono import RegistroDoUsuario


class OrcamentoVersao(RegistroDoUsuario):
    """Só inclusão: mudar o orçamento cria uma versão, e as anteriores ficam no histórico."""

    categoria = models.ForeignKey(Categoria, on_delete=models.PROTECT, related_name="orcamentos")
    mes = models.DateField()  # sempre dia 1
    valor = models.BigIntegerField(null=True)
    so_este_mes = models.BooleanField(default=False)
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "orcamento_versao"
        ordering = ["id"]
        indexes = [models.Index(fields=["usuario", "categoria", "mes"])]
        constraints = [
            models.CheckConstraint(
                condition=Q(valor__isnull=True) | Q(valor__gte=0), name="orcamento_nao_negativo"
            ),
            models.CheckConstraint(condition=Q(mes__day=1), name="orcamento_mes_dia_1"),
        ]
