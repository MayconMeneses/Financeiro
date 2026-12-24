from django.db import models
from django.db.models import Q

from apps.caixa.models import FormaPagamento
from apps.cartoes.models import Cartao
from apps.categorias.models import Categoria
from apps.nucleo.dono import RegistroDoUsuario


class LoteImportacao(RegistroDoUsuario):
    """Área de espera. O arquivo original não é guardado, só o resumo dele."""

    class Estado(models.TextChoices):
        COLUNAS = "colunas", "Falta conferir as colunas"
        REVISAO = "revisao", "Falta revisar e confirmar"
        IMPORTADO = "importado", "Importado"

    nome = models.CharField(max_length=120)
    formato = models.CharField(max_length=5)
    resumo = models.CharField(max_length=64)
    cartao = models.ForeignKey(Cartao, null=True, on_delete=models.PROTECT)
    estado = models.CharField(max_length=10, choices=Estado, default=Estado.COLUNAS)
    aviso = models.CharField(max_length=300, blank=True)
    mapa = models.JSONField(default=dict)
    criado_em = models.DateTimeField(auto_now_add=True)
    importado_em = models.DateTimeField(null=True)

    class Meta:
        db_table = "lote_importacao"
        ordering = ["-id"]
        indexes = [models.Index(fields=["usuario", "resumo"])]


class LinhaImportacao(RegistroDoUsuario):
    class Destino(models.TextChoices):
        IGNORAR = "ignorar", "Não importar"
        DESPESA = "despesa", "Nova despesa paga"
        RECEITA = "receita", "Nova receita recebida"
        COMPRA = "compra", "Compra no cartão"
        BAIXAR = "baixar", "Pagar conta já cadastrada"
        QUITAR = "quitar", "Quitar conta por este valor"
        RECEBER = "receber", "Receber receita já prevista"
        ENCERRAR = "encerrar", "Encerrar receita por este valor"
        FATURA = "fatura", "Pagar fatura"

    lote = models.ForeignKey(LoteImportacao, on_delete=models.CASCADE, related_name="linhas")
    numero = models.PositiveIntegerField()  # posição no arquivo
    celulas = models.JSONField(default=list)  # apagadas depois de importar
    data = models.DateField(null=True)
    valor = models.BigIntegerField(null=True)  # negativo é saída
    descricao = models.CharField(max_length=120, blank=True)
    forma = models.CharField(max_length=20, choices=FormaPagamento, default=FormaPagamento.OUTRO)
    categoria = models.ForeignKey(Categoria, null=True, on_delete=models.PROTECT)
    destino = models.CharField(max_length=10, choices=Destino, default=Destino.IGNORAR)
    alvo = models.BigIntegerField(null=True)  # conta, receita ou fatura que recebe a baixa
    impressao = models.CharField(max_length=64, blank=True)
    repetida = models.CharField(max_length=200, blank=True)
    aviso = models.CharField(max_length=200, blank=True)
    erro = models.CharField(max_length=200, blank=True)
    # Registro criado: rota de detalhe e número, para abrir a partir do resultado.
    rota = models.CharField(max_length=40, blank=True)
    registro = models.BigIntegerField(null=True)

    class Meta:
        db_table = "linha_importacao"
        ordering = ["numero"]
        indexes = [models.Index(fields=["usuario", "impressao"])]
        constraints = [
            models.UniqueConstraint(fields=["lote", "numero"], name="linha_unica_no_lote"),
            models.CheckConstraint(
                condition=Q(rota="", registro=None) | ~Q(rota="") & Q(registro__isnull=False),
                name="linha_registro_coerente",
            ),
        ]
