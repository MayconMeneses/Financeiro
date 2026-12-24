"""Lançamentos no caixa. Nenhum outro módulo cria movimentos diretamente."""

from collections.abc import Sequence
from datetime import date
from uuid import UUID

from django.db import IntegrityError, transaction
from django.db.models import Sum

from apps.auditoria.servicos import registrar
from apps.caixa.models import ChaveOperacao, Configuracao, Movimento
from apps.categorias.servicos import criar_iniciais


class OperacaoRepetida(Exception):
    """O mesmo formulário já foi gravado."""


class OperacaoInvalida(Exception):
    """A operação não faz sentido no estado atual. A mensagem é exibida ao usuário."""


def usar_chave(usuario, chave: UUID) -> None:
    """Chamar dentro da transação da operação: se ela falhar, a chave volta a valer."""
    try:
        with transaction.atomic():
            ChaveOperacao.objects.create(usuario=usuario, chave=chave)
    except IntegrityError as erro:
        raise OperacaoRepetida from erro


def lancar(
    usuario, *, data: date, valor: int, forma: str, descricao: str, tipo: str | None = None
) -> Movimento:
    """Valor positivo é entrada; negativo é saída."""
    tipo = tipo or (Movimento.Tipo.RECEBIMENTO if valor > 0 else Movimento.Tipo.PAGAMENTO)
    return Movimento.objects.create(
        usuario=usuario, data=data, valor=valor, tipo=tipo, forma=forma, descricao=descricao
    )


def estornar(movimento: Movimento) -> Movimento:
    """Anula um lançamento errado na mesma data, para o saldo de cada dia ficar correto."""
    return Movimento.objects.create(
        usuario=movimento.usuario,
        data=movimento.data,
        valor=-movimento.valor,
        tipo=Movimento.Tipo.ESTORNO,
        forma=movimento.forma,
        descricao=movimento.descricao,
        estorna=movimento,
    )


def configuracao(usuario) -> Configuracao | None:
    return Configuracao.objects.do_usuario(usuario).first()


@transaction.atomic
def configurar(usuario, dados: dict, ip: str) -> Configuracao:
    campos = (
        "saldo_inicial",
        "data_inicial",
        "renda_referencia",
        "meta_guardar",
        "percentual_guardar",
    )
    atual = Configuracao.objects.select_for_update().filter(usuario=usuario).first()
    antes = {c: _texto(getattr(atual, c)) for c in campos} if atual else None
    config = atual or Configuracao(usuario=usuario)
    for campo in campos:
        setattr(config, campo, dados[campo])
    config.save()
    if atual is None:
        criar_iniciais(usuario)
    depois = {c: _texto(getattr(config, c)) for c in campos}
    if antes != depois:
        registrar(
            "caixa.configurado", usuario=usuario, objeto=config, antes=antes, depois=depois, ip=ip
        )
    return config


def _texto(valor):
    return valor.isoformat() if isinstance(valor, date) else valor


def movimentos_por_dia(usuario) -> Sequence[tuple[date, int]]:
    return list(
        Movimento.objects.do_usuario(usuario)
        .values("data")
        .annotate(total=Sum("valor"))
        .order_by("data")
        .values_list("data", "total")
    )
