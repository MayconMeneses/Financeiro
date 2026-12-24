from django.db import models
from django.db.models import Q

from apps.caixa.models import FormaPagamento
from apps.categorias.models import Categoria
from apps.nucleo.dono import RegistroDoUsuario


class TipoDespesa(models.TextChoices):
    FIXA = "fixa", "Fixa"
    VARIAVEL = "variavel", "Variável"
    EVENTUAL = "eventual", "Eventual"


class Responsabilidade(models.TextChoices):
    PESSOAL = "pessoal", "Pessoal"
    FAMILIAR = "familiar", "Familiar"


class Recorrencia(RegistroDoUsuario):
    class Frequencia(models.TextChoices):
        MENSAL = "mensal", "Todo mês"
        SEMANAL = "semanal", "Toda semana"
        ANUAL = "anual", "Todo ano"
        PERSONALIZADA = "personalizada", "A cada tantos dias"

    descricao = models.CharField("descrição", max_length=120)
    categoria = models.ForeignKey(Categoria, on_delete=models.PROTECT)
    tipo = models.CharField(max_length=10, choices=TipoDespesa, default=TipoDespesa.FIXA)
    valor = models.BigIntegerField()
    valor_estimado = models.BooleanField(default=False)
    forma = models.CharField(max_length=20, choices=FormaPagamento, blank=True)
    # Com cartão, cada ocorrência vira uma compra na fatura em vez de uma despesa.
    cartao = models.ForeignKey("cartoes.Cartao", null=True, on_delete=models.PROTECT)
    responsabilidade = models.CharField(
        max_length=10, choices=Responsabilidade, default=Responsabilidade.PESSOAL
    )
    frequencia = models.CharField(max_length=15, choices=Frequencia)
    intervalo_dias = models.PositiveSmallIntegerField(null=True, blank=True)
    primeira = models.DateField()
    termina_em = models.DateField(null=True, blank=True)
    gerado_ate = models.DateField(null=True)
    encerrada_em = models.DateTimeField(null=True)

    class Meta:
        db_table = "recorrencia"
        ordering = ["descricao"]
        constraints = [
            models.CheckConstraint(condition=Q(valor__gt=0), name="recorrencia_positiva"),
            models.CheckConstraint(
                condition=~Q(frequencia="personalizada") | Q(intervalo_dias__gte=1),
                name="recorrencia_intervalo",
            ),
            models.CheckConstraint(
                condition=Q(cartao__isnull=True) & ~Q(forma="") | Q(cartao__isnull=False, forma=""),
                name="recorrencia_forma_ou_cartao",
            ),
        ]
