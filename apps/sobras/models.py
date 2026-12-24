from django.db import models
from django.db.models import Q

from apps.despesas.models import Despesa
from apps.investimentos.models import EventoInvestimento
from apps.nucleo.dono import RegistroDoUsuario
from apps.reservas.models import Alocacao


class Destinacao(RegistroDoUsuario):
    """O destino aprovado para a economia de uma despesa. A economia em si é calculada."""

    despesa = models.ForeignKey(Despesa, on_delete=models.PROTECT, related_name="destinacoes")
    valor = models.BigIntegerField()
    alocacao = models.OneToOneField(Alocacao, null=True, on_delete=models.PROTECT)
    evento = models.OneToOneField(EventoInvestimento, null=True, on_delete=models.PROTECT)
    data = models.DateField()
    desfeita_em = models.DateTimeField(null=True)
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "destinacao_sobra"
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["despesa"], condition=Q(desfeita_em=None), name="destinacao_unica"
            ),
            models.CheckConstraint(condition=Q(valor__gt=0), name="destinacao_positiva"),
            models.CheckConstraint(
                condition=Q(alocacao__isnull=True) | Q(evento__isnull=True),
                name="destinacao_um_destino",
            ),
        ]

    @property
    def destino(self) -> str:
        if self.alocacao:
            return str(self.alocacao.cofre)
        return str(self.evento.investimento) if self.evento else "Dinheiro livre"

    @property
    def excedente(self) -> int:
        """Quanto foi destinado além da economia de agora. `despesa` vem com os totais."""
        return max(0, self.valor - self.despesa.economia)
