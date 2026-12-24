from django.db import models
from django.db.models import Q

from apps.cartoes.models import Antecipacao, Compra, PagamentoFatura
from apps.despesas.models import Despesa, Pagamento
from apps.familia.models import Reembolso
from apps.nucleo.dono import RegistroDoUsuario
from apps.receitas.models import Recebimento, Receita

ALVOS = (
    "despesa", "pagamento", "receita", "recebimento", "compra", "pagamento_fatura", "antecipacao",
    "reembolso",
)  # fmt: skip


def _exatamente_um() -> Q:
    condicao = Q()
    for escolhido in ALVOS:
        condicao |= Q(**{f"{alvo}__isnull": alvo != escolhido for alvo in ALVOS})
    return condicao


class Comprovante(RegistroDoUsuario):
    """Dados de listagem. O arquivo fica em ComprovanteConteudo e só é lido ao abrir."""

    despesa = models.ForeignKey(Despesa, null=True, on_delete=models.PROTECT)
    pagamento = models.ForeignKey(Pagamento, null=True, on_delete=models.PROTECT)
    receita = models.ForeignKey(Receita, null=True, on_delete=models.PROTECT)
    recebimento = models.ForeignKey(Recebimento, null=True, on_delete=models.PROTECT)
    compra = models.ForeignKey(Compra, null=True, on_delete=models.PROTECT)
    pagamento_fatura = models.ForeignKey(PagamentoFatura, null=True, on_delete=models.PROTECT)
    antecipacao = models.ForeignKey(Antecipacao, null=True, on_delete=models.PROTECT)
    reembolso = models.ForeignKey(Reembolso, null=True, on_delete=models.PROTECT)
    nome = models.CharField(max_length=120)
    tipo = models.CharField(max_length=20)
    tamanho = models.PositiveIntegerField()
    resumo = models.CharField(max_length=64)
    enviado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "comprovante"
        ordering = ["-id"]
        indexes = [models.Index(fields=["usuario", "resumo"])]
        constraints = [models.CheckConstraint(condition=_exatamente_um(), name="comprovante_alvo")]


class ComprovanteConteudo(RegistroDoUsuario):
    comprovante = models.OneToOneField(
        Comprovante, primary_key=True, on_delete=models.CASCADE, related_name="conteudo"
    )
    cifrado = models.BinaryField()

    class Meta:
        db_table = "comprovante_conteudo"
