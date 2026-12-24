from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from apps.caixa.models import Movimento
from apps.cartoes.models import Compra
from apps.despesas.models import Despesa
from apps.nucleo.dono import RegistroDoUsuario


class Pessoa(RegistroDoUsuario):
    """Só um nome ou apelido. Não tem acesso ao sistema."""

    nome = models.CharField(max_length=60)
    arquivada = models.BooleanField(default=False)

    class Meta:
        db_table = "pessoa"
        ordering = ["nome"]
        constraints = [
            models.UniqueConstraint("usuario", Lower("nome"), name="pessoa_sem_repeticao")
        ]

    def __str__(self) -> str:
        return self.nome


class Divisao(RegistroDoUsuario):
    """A parte de outra pessoa em uma conta.

    Se quem pagou foi a pessoa, a despesa ligada vale só a parte do usuário: é o que ele deve.
    """

    class QuemPagou(models.TextChoices):
        EU = "eu", "Eu"
        PESSOA = "pessoa", "A outra pessoa"

    pessoa = models.ForeignKey(Pessoa, on_delete=models.PROTECT, related_name="divisoes")
    despesa = models.ForeignKey(
        Despesa, null=True, on_delete=models.CASCADE, related_name="divisoes"
    )
    compra = models.ForeignKey(Compra, null=True, on_delete=models.CASCADE, related_name="divisoes")
    quem_pagou = models.CharField(max_length=10, choices=QuemPagou, default=QuemPagou.EU)
    valor = models.BigIntegerField()
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "divisao_despesa"
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(fields=["despesa", "pessoa"], name="divisao_despesa_unica"),
            models.UniqueConstraint(fields=["compra", "pessoa"], name="divisao_compra_unica"),
            models.CheckConstraint(
                condition=Q(despesa__isnull=False, compra__isnull=True)
                | Q(despesa__isnull=True, compra__isnull=False, quem_pagou="eu"),
                name="divisao_alvo",
            ),
            models.CheckConstraint(
                condition=Q(valor__gt=0) | Q(valor=0, quem_pagou="pessoa"), name="divisao_valor"
            ),
        ]

    @property
    def conta(self) -> Despesa | Compra:
        return self.despesa or self.compra  # type: ignore[return-value]

    @property
    def recebido(self) -> int:
        return sum(r.valor for r in self.reembolsos.all() if not r.estornado)

    @property
    def pendente(self) -> int:
        """Quanto a pessoa ainda deve ao usuário."""
        if self.quem_pagou != self.QuemPagou.EU or self.conta.cancelada_em:
            return 0
        return max(0, self.valor - self.recebido)


class Reembolso(RegistroDoUsuario):
    """Entra no saldo e reduz o valor a receber. Nunca é receita."""

    divisao = models.ForeignKey(Divisao, on_delete=models.PROTECT, related_name="reembolsos")
    movimento = models.OneToOneField(Movimento, on_delete=models.PROTECT)
    valor = models.BigIntegerField()
    data = models.DateField()
    estornado = models.BooleanField(default=False)

    class Meta:
        db_table = "reembolso"
        ordering = ["data", "id"]
        constraints = [models.CheckConstraint(condition=Q(valor__gt=0), name="reembolso_positivo")]
