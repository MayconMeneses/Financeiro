from django.db import models
from django.db.models import Q

from apps.caixa.models import FormaPagamento, Movimento
from apps.categorias.models import Categoria
from apps.dominio import calculos
from apps.nucleo.dono import ConsultaDoUsuario, RegistroDoUsuario
from apps.nucleo.tempo import hoje
from apps.recorrencias.models import Recorrencia, Responsabilidade, TipoDespesa


class ConsultaDespesa(ConsultaDoUsuario):
    def com_total(self):
        validos = Q(pagamentos__estornado=False)
        # Agrupar descarta a ordem padrão do modelo: ela precisa ser dita aqui.
        return (
            self.select_related("categoria__pai")
            .annotate(
                realizado=models.functions.Coalesce(
                    models.Sum("pagamentos__valor", filter=validos),
                    0,
                    output_field=models.BigIntegerField(),
                )
            )
            .order_by("vencimento", "id")
        )


class Despesa(RegistroDoUsuario):
    descricao = models.CharField("descrição", max_length=120)
    categoria = models.ForeignKey(Categoria, on_delete=models.PROTECT)
    tipo = models.CharField(max_length=10, choices=TipoDespesa, default=TipoDespesa.VARIAVEL)
    previsto = models.BigIntegerField()
    vencimento = models.DateField()
    forma = models.CharField(max_length=20, choices=FormaPagamento)
    responsabilidade = models.CharField(
        max_length=10, choices=Responsabilidade, default=Responsabilidade.PESSOAL
    )
    observacoes = models.TextField(max_length=1000, blank=True)
    recorrencia = models.ForeignKey(
        Recorrencia, null=True, on_delete=models.PROTECT, related_name="despesas"
    )
    ocorrencia = models.DateField(null=True)
    quitada = models.BooleanField(default=False)
    cancelada_em = models.DateTimeField(null=True)
    criada_em = models.DateTimeField(auto_now_add=True)

    objects = ConsultaDespesa.as_manager()  # type: ignore[misc]

    class Meta:
        db_table = "despesa"
        ordering = ["vencimento", "id"]
        indexes = [models.Index(fields=["usuario", "vencimento"])]
        constraints = [
            models.CheckConstraint(condition=Q(previsto__gt=0), name="despesa_valor_positivo"),
            models.UniqueConstraint(fields=["recorrencia", "ocorrencia"], name="ocorrencia_unica"),
        ]

    realizado: int  # anotado por com_total()

    @property
    def data(self):
        return self.vencimento

    @property
    def situacao(self) -> calculos.Situacao:
        return calculos.situacao_despesa(
            self.previsto,
            self.realizado,
            self.vencimento,
            hoje(),
            quitada=self.quitada,
            cancelada=self.cancelada_em is not None,
        )

    @property
    def restante(self) -> int:
        fechada = self.quitada or self.cancelada_em is not None
        return calculos.restante(self.previsto, self.realizado, fechada=fechada)

    @property
    def diferenca(self) -> int:
        if self.cancelada_em is not None:
            return 0
        return calculos.diferenca(self.previsto, self.realizado, fechada=self.quitada)

    @property
    def excesso(self) -> int:
        return max(0, -self.diferenca)

    @property
    def economia(self) -> int:
        return max(0, self.diferenca)


class Pagamento(RegistroDoUsuario):
    despesa = models.ForeignKey(Despesa, on_delete=models.PROTECT, related_name="pagamentos")
    movimento = models.OneToOneField(Movimento, on_delete=models.PROTECT)
    valor = models.BigIntegerField()
    data = models.DateField()
    estornado = models.BooleanField(default=False)

    class Meta:
        db_table = "pagamento_despesa"
        ordering = ["data", "id"]
        constraints = [models.CheckConstraint(condition=Q(valor__gt=0), name="pagamento_positivo")]
