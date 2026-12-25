from django.conf import settings
from django.db import models

from apps.nucleo.dono import RegistroDoUsuario


class LigacaoCentral(models.Model):
    """Cliente cadastrado no painel central. Existe antes da conta: por isso não tem dono.

    Nenhuma tela lê esta tabela. O que o cliente vê fica em SituacaoCentral, com isolamento.
    """

    cliente = models.PositiveBigIntegerField(unique=True)
    nome = models.CharField(max_length=80)
    email = models.EmailField()
    chave_cifrada = models.BinaryField()
    # Nulo, e não vazio: o valor é único, e várias ligações já ativadas ficam sem ele.
    ativacao_hash = models.CharField(max_length=64, unique=True, null=True)  # noqa: DJ001
    ativacao_ate = models.DateTimeField(null=True)
    conta = models.OneToOneField(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.CASCADE, related_name="+"
    )

    class Meta:
        db_table = "ligacao_central"


class PedidoCentral(models.Model):
    """Pedidos já recebidos. O mesmo pedido assinado não vale duas vezes."""

    numero = models.CharField(max_length=32, unique=True)
    recebido_em = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "pedido_central"


class SituacaoCentral(RegistroDoUsuario):
    """Último resumo do plano recebido do painel central. É ele que decide o bloqueio."""

    TESTE, ATRASO, SUSPENSA, CANCELANDO = "trial", "past_due", "suspended", "cancel_at_period_end"

    situacao = models.CharField(max_length=40)
    bloqueada = models.BooleanField()
    centavos = models.PositiveIntegerField()
    plano = models.CharField(max_length=40)
    vence_em = models.DateTimeField()
    tolerancia_ate = models.DateTimeField(null=True)
    renova = models.BooleanField()
    recebida_em = models.DateTimeField()

    class Meta:
        db_table = "situacao_central"
        constraints = [models.UniqueConstraint(fields=["usuario"], name="situacao_central_unica")]

    @property
    def pode_pagar(self) -> bool:
        return self.centavos > 0 and not self.renova and self.situacao != self.SUSPENSA
