from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from apps.categorias.models import Categoria
from apps.nucleo.dono import RegistroDoUsuario


class Cofre(RegistroDoUsuario):
    """Uma finalidade para o dinheiro guardado: a reserva, um objetivo ou despesas futuras."""

    class Tipo(models.TextChoices):
        RESERVA = "reserva", "Reserva de emergência"
        OBJETIVO = "objetivo", "Objetivo"
        DESPESAS = "despesas", "Despesas futuras"

    class Prioridade(models.IntegerChoices):
        ALTA = 1, "Alta"
        MEDIA = 2, "Média"
        BAIXA = 3, "Baixa"

    tipo = models.CharField(max_length=10, choices=Tipo)
    nome = models.CharField(max_length=60)
    meta = models.BigIntegerField(null=True)  # vazia na reserva: calculada
    etapa = models.PositiveSmallIntegerField(default=3)  # meses de despesas essenciais
    prazo = models.DateField(null=True)
    prioridade = models.PositiveSmallIntegerField(choices=Prioridade, default=Prioridade.MEDIA)
    categoria = models.ForeignKey(Categoria, null=True, on_delete=models.PROTECT)
    observacoes = models.TextField(max_length=1000, blank=True)
    arquivado_em = models.DateTimeField(null=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "cofre"
        ordering = ["prioridade", "prazo", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["usuario", "tipo"],
                condition=Q(tipo__in=["reserva", "despesas"]),
                name="cofre_unico_por_tipo",
            ),
            models.UniqueConstraint(
                "usuario", Lower("nome"), condition=Q(arquivado_em=None), name="cofre_nome_unico"
            ),
            models.CheckConstraint(
                condition=Q(meta__isnull=True) & ~Q(tipo="objetivo") | Q(meta__gt=0),
                name="cofre_meta",
            ),
            models.CheckConstraint(condition=Q(etapa__in=[1, 3, 6]), name="cofre_etapa"),
        ]

    def __str__(self) -> str:
        return self.nome


class Alocacao(RegistroDoUsuario):
    """Dinheiro que continua no saldo, mas deixa de ser livre. Só inclusão."""

    cofre = models.ForeignKey(Cofre, on_delete=models.PROTECT, related_name="alocacoes")
    valor = models.BigIntegerField()  # negativo quando sai da finalidade
    data = models.DateField()
    motivo = models.CharField(max_length=120)
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "alocacao"
        ordering = ["-id"]
        constraints = [models.CheckConstraint(condition=~Q(valor=0), name="alocacao_nao_zero")]
