from django.db import models
from django.db.models.functions import Lower

from apps.nucleo.dono import RegistroDoUsuario


class Natureza(models.TextChoices):
    DESPESA = "despesa", "Despesa"
    RECEITA = "receita", "Receita"


class Categoria(RegistroDoUsuario):
    nome = models.CharField(max_length=60)
    natureza = models.CharField(max_length=10, choices=Natureza)
    pai = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="filhas"
    )
    essencial = models.BooleanField(default=False)
    arquivada = models.BooleanField(default=False)

    class Meta:
        db_table = "categoria"
        ordering = ["nome"]
        constraints = [
            models.UniqueConstraint(
                "usuario", "natureza", "pai", Lower("nome"),
                name="categoria_sem_repeticao", nulls_distinct=False,
            )
        ]  # fmt: skip

    def __str__(self) -> str:
        return f"{self.pai.nome} › {self.nome}" if self.pai else self.nome
