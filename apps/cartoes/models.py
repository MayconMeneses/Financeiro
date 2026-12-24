from django.db import models
from django.db.models import Q

from apps.caixa.models import Movimento
from apps.categorias.models import Categoria
from apps.nucleo.dono import RegistroDoUsuario

DIA = Q(dia_fechamento__range=(1, 31), dia_vencimento__range=(1, 31))


class Cartao(RegistroDoUsuario):
    """Nunca guarda o número do cartão."""

    nome = models.CharField(max_length=60)
    instituicao = models.CharField(max_length=60)
    bandeira = models.CharField(max_length=30, blank=True)
    limite = models.BigIntegerField(null=True, blank=True)
    limite_disponivel = models.BigIntegerField(null=True, blank=True)
    dia_fechamento = models.PositiveSmallIntegerField()
    dia_vencimento = models.PositiveSmallIntegerField()
    arquivado = models.BooleanField(default=False)
    observacoes = models.TextField(max_length=1000, blank=True)

    class Meta:
        db_table = "cartao"
        ordering = ["nome"]
        constraints = [
            models.UniqueConstraint(fields=["usuario", "nome"], name="cartao_sem_repeticao"),
            models.CheckConstraint(condition=DIA, name="cartao_dias_validos"),
        ]

    def __str__(self) -> str:
        return self.nome


class Fatura(RegistroDoUsuario):
    """Uma por cartão e mês de fechamento. Valores e situação são sempre calculados."""

    cartao = models.ForeignKey(Cartao, on_delete=models.PROTECT, related_name="faturas")
    competencia = models.DateField()
    fechamento = models.DateField()
    vencimento = models.DateField()

    class Meta:
        db_table = "fatura"
        ordering = ["cartao", "competencia"]
        constraints = [
            models.UniqueConstraint(fields=["cartao", "competencia"], name="fatura_unica"),
            models.CheckConstraint(
                condition=Q(vencimento__gte=models.F("fechamento"), competencia__day=1),
                name="fatura_datas_coerentes",
            ),
        ]


class Compra(RegistroDoUsuario):
    cartao = models.ForeignKey(Cartao, on_delete=models.PROTECT, related_name="compras")
    descricao = models.CharField(max_length=120)
    estabelecimento = models.CharField(max_length=80, blank=True)
    categoria = models.ForeignKey(Categoria, on_delete=models.PROTECT)
    responsabilidade = models.CharField(max_length=10, default="pessoal")
    data = models.DateField(null=True)
    valor_total = models.BigIntegerField()
    parcelas_total = models.PositiveSmallIntegerField(default=1)
    pagas_antes = models.PositiveSmallIntegerField(default=0)
    # Parcelamento anterior ao sistema: só as parcelas pendentes são criadas.
    existente = models.BooleanField(default=False)
    custo_informado = models.CharField(max_length=80, blank=True)
    valor_financiado = models.BigIntegerField(null=True)
    condicoes = models.CharField(max_length=200, blank=True)
    cotacao_valor = models.BigIntegerField(null=True)
    cotacao_data = models.DateField(null=True)
    observacoes = models.TextField(max_length=1000, blank=True)
    recorrencia = models.ForeignKey(
        "recorrencias.Recorrencia", null=True, on_delete=models.PROTECT, related_name="compras"
    )
    ocorrencia = models.DateField(null=True)
    cancelada_em = models.DateTimeField(null=True)
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "compra_cartao"
        ordering = ["-id"]
        indexes = [models.Index(fields=["usuario", "cartao"])]
        constraints = [
            models.CheckConstraint(
                condition=Q(valor_total__gt=0, pagas_antes__lt=models.F("parcelas_total")),
                name="compra_coerente",
            ),
            models.UniqueConstraint(
                fields=["recorrencia", "ocorrencia"], name="compra_ocorrencia_unica"
            ),
        ]


class Antecipacao(RegistroDoUsuario):
    """Só existe depois que o usuário confirma que antecipou no aplicativo do banco."""

    compra = models.ForeignKey(Compra, on_delete=models.PROTECT, related_name="antecipacoes")
    numeros = models.JSONField()
    nominal = models.BigIntegerField()
    valor = models.BigIntegerField()
    consultado_em = models.DateField()
    data = models.DateField()
    movimento = models.OneToOneField(Movimento, null=True, on_delete=models.PROTECT)
    desfeita_em = models.DateTimeField(null=True)
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "antecipacao"
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(nominal__gt=0, valor__gt=0), name="antecipacao_positiva"
            )
        ]

    @property
    def economia(self) -> int:
        return self.nominal - self.valor


class Parcela(RegistroDoUsuario):
    compra = models.ForeignKey(Compra, on_delete=models.CASCADE, related_name="parcelas")
    fatura = models.ForeignKey(Fatura, on_delete=models.PROTECT, related_name="parcelas")
    numero = models.PositiveSmallIntegerField()
    valor = models.BigIntegerField()
    antecipacao = models.ForeignKey(
        Antecipacao, null=True, on_delete=models.PROTECT, related_name="parcelas"
    )

    class Meta:
        db_table = "parcela"
        ordering = ["compra", "numero"]
        constraints = [
            models.UniqueConstraint(fields=["compra", "numero"], name="parcela_unica"),
            models.CheckConstraint(condition=Q(valor__gt=0), name="parcela_positiva"),
        ]


class Ajuste(RegistroDoUsuario):
    class Tipo(models.TextChoices):
        INICIAL = "inicial", "Compras não detalhadas"
        ENCARGO = "encargo", "Juros, multa ou tarifa"
        CREDITO = "credito", "Estorno ou crédito"
        ANTECIPACAO = "antecipacao", "Antecipação de parcelas"

    fatura = models.ForeignKey(Fatura, on_delete=models.PROTECT, related_name="ajustes")
    tipo = models.CharField(max_length=15, choices=Tipo)
    valor = models.BigIntegerField()  # crédito é negativo
    descricao = models.CharField(max_length=120)
    compra = models.ForeignKey(Compra, null=True, on_delete=models.PROTECT, related_name="creditos")
    antecipacao = models.OneToOneField(Antecipacao, null=True, on_delete=models.PROTECT)
    data = models.DateField()
    removido_em = models.DateTimeField(null=True)

    class Meta:
        db_table = "ajuste_fatura"
        ordering = ["data", "id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(tipo="credito", valor__lt=0) | ~Q(tipo="credito") & Q(valor__gt=0),
                name="ajuste_sinal_coerente",
            )
        ]


class PagamentoFatura(RegistroDoUsuario):
    """Liquida a obrigação. Não cria despesa."""

    fatura = models.ForeignKey(Fatura, on_delete=models.PROTECT, related_name="pagamentos")
    movimento = models.OneToOneField(Movimento, on_delete=models.PROTECT)
    valor = models.BigIntegerField()
    data = models.DateField()
    estornado = models.BooleanField(default=False)

    class Meta:
        db_table = "pagamento_fatura"
        ordering = ["data", "id"]
        constraints = [
            models.CheckConstraint(condition=Q(valor__gt=0), name="pagamento_fatura_positivo")
        ]
