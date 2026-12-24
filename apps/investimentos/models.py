from django.db import models
from django.db.models import Q

from apps.caixa.models import Movimento
from apps.nucleo.dono import RegistroDoUsuario
from apps.reservas.models import Alocacao, Cofre


class Investimento(RegistroDoUsuario):
    """Dinheiro separado de verdade, fora do saldo. Tudo é informado pelo usuário."""

    class Tipo(models.TextChoices):
        CAIXINHA = "caixinha", "Caixinha"
        CONTA = "conta", "Outra conta"
        POUPANCA = "poupanca", "Poupança"
        RENDA_FIXA = "renda_fixa", "Renda fixa (CDB, LCI, LCA)"
        TESOURO = "tesouro", "Tesouro Direto"
        FUNDO = "fundo", "Fundo"
        ACOES = "acoes", "Ações e fundos imobiliários"
        PREVIDENCIA = "previdencia", "Previdência"
        OUTRO = "outro", "Outro"

    class Liquidez(models.TextChoices):
        NAO_INFORMADA = "", "Não sei informar"
        IMEDIATA = "imediata", "Resgate no mesmo dia"
        PRAZO = "prazo", "Resgate leva alguns dias"
        VENCIMENTO = "vencimento", "Só no vencimento"

    SEPARADOS = (Tipo.CAIXINHA, Tipo.CONTA, Tipo.POUPANCA)

    nome = models.CharField(max_length=60)
    instituicao = models.CharField(max_length=60, blank=True)
    tipo = models.CharField(max_length=15, choices=Tipo)
    liquidez = models.CharField(max_length=12, choices=Liquidez, blank=True, default="")
    cofre = models.ForeignKey(
        Cofre, null=True, on_delete=models.PROTECT, related_name="investimentos"
    )
    observacoes = models.TextField(max_length=1000, blank=True)
    encerrado_em = models.DateTimeField(null=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "investimento"
        ordering = ["nome", "id"]

    def __str__(self) -> str:
        return self.nome

    @property
    def validos(self) -> list[EventoInvestimento]:
        return [e for e in self.eventos.all() if not e.estornado]

    @property
    def saldo(self) -> int:
        return sum(e.valor for e in self.validos)

    @property
    def aplicado(self) -> int:
        """Colocado menos resgatado, sem rendimentos."""
        fora = (EventoInvestimento.Tipo.RENDIMENTO, EventoInvestimento.Tipo.ATUALIZACAO)
        return sum(e.valor for e in self.validos if e.tipo not in fora)

    @property
    def ultimo(self) -> EventoInvestimento | None:
        return max(self.validos, key=lambda e: e.pk, default=None)

    @property
    def primeiro(self) -> EventoInvestimento | None:
        return min(self.validos, key=lambda e: e.pk, default=None)


class EventoInvestimento(RegistroDoUsuario):
    """O saldo do investimento é a soma dos eventos válidos."""

    class Tipo(models.TextChoices):
        EXISTENTE = "existente", "Valor que já existia"
        APLICACAO = "aplicacao", "Aplicação"
        RESGATE = "resgate", "Resgate"
        RENDIMENTO = "rendimento", "Rendimento informado"
        ATUALIZACAO = "atualizacao", "Atualização de saldo"

    investimento = models.ForeignKey(Investimento, on_delete=models.PROTECT, related_name="eventos")
    tipo = models.CharField(max_length=12, choices=Tipo)
    valor = models.BigIntegerField()  # efeito no saldo do investimento
    data = models.DateField()
    motivo = models.CharField(max_length=120, blank=True)
    movimento = models.OneToOneField(Movimento, null=True, on_delete=models.PROTECT)
    alocacao = models.OneToOneField(Alocacao, null=True, on_delete=models.PROTECT)
    estornado = models.BooleanField(default=False)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "evento_investimento"
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(tipo="aplicacao", valor__gt=0, movimento__isnull=False)
                | Q(tipo="resgate", valor__lt=0, movimento__isnull=False)
                | Q(tipo__in=["existente", "rendimento"], valor__gt=0, movimento__isnull=True)
                | Q(tipo="atualizacao", movimento__isnull=True),
                name="evento_investimento_coerente",
            )
        ]
