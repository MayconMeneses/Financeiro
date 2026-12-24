from django.db import models
from django.db.models import Q

from apps.nucleo.dono import RegistroDoUsuario


class FormaPagamento(models.TextChoices):
    """Cartão de crédito não aparece: a compra vira obrigação e só a fatura mexe no caixa."""

    PIX = "pix", "Pix"
    DEBITO = "debito", "Cartão de débito"
    DINHEIRO = "dinheiro", "Dinheiro"
    BOLETO = "boleto", "Boleto"
    TRANSFERENCIA = "transferencia", "Transferência"
    OUTRO = "outro", "Outro"


class Configuracao(RegistroDoUsuario):
    saldo_inicial = models.BigIntegerField()
    data_inicial = models.DateField()
    renda_referencia = models.BigIntegerField(default=0)
    meta_guardar = models.BigIntegerField(default=5_000)
    # Quanto da sobra vai para o plano de guardar. O resto continua livre.
    percentual_guardar = models.PositiveSmallIntegerField(default=50)

    class Meta:
        db_table = "configuracao"
        constraints = [
            models.UniqueConstraint(fields=["usuario"], name="configuracao_unica"),
            models.CheckConstraint(
                condition=Q(renda_referencia__gte=0, meta_guardar__gte=0),
                name="configuracao_nao_negativa",
            ),
            models.CheckConstraint(
                condition=Q(percentual_guardar__lte=100), name="configuracao_percentual"
            ),
        ]


class Movimento(RegistroDoUsuario):
    """Única fonte do saldo. O banco só permite incluir: correção é feita por estorno."""

    class Tipo(models.TextChoices):
        RECEBIMENTO = "recebimento", "Recebimento"
        PAGAMENTO = "pagamento", "Pagamento"
        ESTORNO = "estorno", "Estorno"
        REEMBOLSO = "reembolso", "Reembolso"  # não é receita
        # Troca de lugar do próprio dinheiro: nem despesa, nem receita.
        APLICACAO = "aplicacao", "Aplicação"
        RESGATE = "resgate", "Resgate"

    data = models.DateField()
    valor = models.BigIntegerField()
    tipo = models.CharField(max_length=20, choices=Tipo)
    forma = models.CharField(max_length=20, choices=FormaPagamento)
    descricao = models.CharField(max_length=120)
    estorna = models.OneToOneField(
        "self", null=True, on_delete=models.PROTECT, related_name="estornado_por"
    )
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "movimento_caixa"
        indexes = [models.Index(fields=["usuario", "data"])]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    tipo__in=["recebimento", "reembolso", "resgate"],
                    valor__gt=0,
                    estorna__isnull=True,
                )
                | Q(tipo__in=["pagamento", "aplicacao"], valor__lt=0, estorna__isnull=True)
                | Q(tipo="estorno", estorna__isnull=False) & ~Q(valor=0),
                name="movimento_sinal_coerente",
            )
        ]


class ChaveOperacao(RegistroDoUsuario):
    """Impede gravar duas vezes o mesmo formulário."""

    chave = models.UUIDField()
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "chave_operacao"
        constraints = [models.UniqueConstraint(fields=["usuario", "chave"], name="operacao_unica")]
