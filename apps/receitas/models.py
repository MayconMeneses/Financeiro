from django.db import models
from django.db.models import Q

from apps.caixa.models import Movimento
from apps.categorias.models import Categoria
from apps.dominio import calculos
from apps.nucleo.dono import ConsultaDoUsuario, RegistroDoUsuario
from apps.nucleo.tempo import hoje


class ConsultaReceita(ConsultaDoUsuario):
    def com_total(self):
        validos = Q(recebimentos__estornado=False)
        # Agrupar descarta a ordem padrão do modelo: ela precisa ser dita aqui.
        return (
            self.select_related("categoria__pai")
            .annotate(
                realizado=models.functions.Coalesce(
                    models.Sum("recebimentos__valor", filter=validos),
                    0,
                    output_field=models.BigIntegerField(),
                )
            )
            .order_by("data_prevista", "id")
        )


class Receita(RegistroDoUsuario):
    descricao = models.CharField("descrição", max_length=120)
    origem = models.CharField(max_length=80, blank=True)
    categoria = models.ForeignKey(Categoria, on_delete=models.PROTECT)
    previsto = models.BigIntegerField()
    data_prevista = models.DateField()
    extraordinaria = models.BooleanField(default=False)
    observacoes = models.TextField(max_length=1000, blank=True)
    encerrada = models.BooleanField(default=False)
    cancelada_em = models.DateTimeField(null=True)
    criada_em = models.DateTimeField(auto_now_add=True)

    objects = ConsultaReceita.as_manager()  # type: ignore[misc]

    class Meta:
        db_table = "receita"
        ordering = ["data_prevista", "id"]
        indexes = [models.Index(fields=["usuario", "data_prevista"])]
        constraints = [
            models.CheckConstraint(condition=Q(previsto__gt=0), name="receita_valor_positivo")
        ]

    realizado: int  # anotado por com_total()

    @property
    def data(self):
        return self.data_prevista

    @property
    def situacao(self) -> calculos.Situacao:
        return calculos.situacao_receita(
            self.previsto,
            self.realizado,
            encerrada=self.encerrada,
            cancelada=self.cancelada_em is not None,
        )

    @property
    def restante(self) -> int:
        fechada = self.encerrada or self.cancelada_em is not None
        return calculos.restante(self.previsto, self.realizado, fechada=fechada)

    @property
    def atrasada(self) -> bool:
        return self.restante > 0 and self.data_prevista < hoje()


class Recebimento(RegistroDoUsuario):
    receita = models.ForeignKey(Receita, on_delete=models.PROTECT, related_name="recebimentos")
    movimento = models.OneToOneField(Movimento, on_delete=models.PROTECT)
    valor = models.BigIntegerField()
    data = models.DateField()
    estornado = models.BooleanField(default=False)

    class Meta:
        db_table = "recebimento"
        ordering = ["data", "id"]
        constraints = [
            models.CheckConstraint(condition=Q(valor__gt=0), name="recebimento_positivo")
        ]
