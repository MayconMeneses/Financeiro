from django.db import models
from django.db.models import Q

from apps.assinaturas import planos
from apps.nucleo.dono import RegistroDoUsuario


class Assinatura(RegistroDoUsuario):
    """Prazo de uso da conta e a assinatura mensal no Mercado Pago. Nenhum dado de cartão."""

    class Mensal(models.TextChoices):
        NENHUMA = "", "Nenhuma"
        PENDENTE = "pending", "Aguardando pagamento"
        ATIVA = "authorized", "Ativa"
        PAUSADA = "paused", "Pausada"
        CANCELADA = "cancelled", "Cancelada"

    referencia = models.CharField(max_length=60, unique=True)
    teste_ate = models.DateField()
    # Recalculado a partir dos pagamentos válidos. Nunca é alterado de outra forma.
    pago_ate = models.DateField(null=True)
    mensal_numero = models.CharField(max_length=64, blank=True)
    mensal_situacao = models.CharField(max_length=12, choices=Mensal, blank=True)
    # A primeira vez em que o pagamento mensal foi autorizado. Não volta a mudar.
    autorizada_em = models.DateField(null=True)
    # Quando a pessoa abriu um pagamento pela última vez. Sem isso, não há o que conferir.
    pedido_em = models.DateTimeField(null=True)
    conferida_em = models.DateTimeField(null=True)

    class Meta:
        db_table = "assinatura"
        constraints = [models.UniqueConstraint(fields=["usuario"], name="uma_assinatura_por_conta")]

    @property
    def mensal_em_curso(self) -> bool:
        return self.mensal_situacao in (self.Mensal.ATIVA, self.Mensal.PAUSADA)

    @property
    def mensal_aberta(self) -> bool:
        """Ainda pode gerar cobrança."""
        return self.mensal_em_curso or self.mensal_situacao == self.Mensal.PENDENTE


class PagamentoAssinatura(RegistroDoUsuario):
    """Pagamento da assinatura do sistema, como informado pelo Mercado Pago."""

    # Um pagamento em disputa segue valendo até o resultado.
    VALIDAS = ("approved", "in_mediation")

    numero = models.CharField(max_length=64, unique=True)
    plano = models.CharField(
        max_length=6, choices=[(planos.MENSAL, "Mensal"), (planos.ANUAL, "Anual")]
    )
    valor = models.BigIntegerField()
    situacao = models.CharField(max_length=20)
    aprovado_em = models.DateTimeField()

    class Meta:
        db_table = "pagamento_assinatura"
        ordering = ["-aprovado_em", "-id"]
        constraints = [
            models.CheckConstraint(condition=Q(valor__gt=0), name="pagamento_assinatura_positivo")
        ]
