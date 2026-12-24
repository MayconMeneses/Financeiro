from datetime import date
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from apps.auditoria.servicos import registrar
from apps.caixa import servicos as caixa
from apps.caixa.servicos import OperacaoInvalida
from apps.despesas.models import Despesa, Pagamento
from apps.familia.limites import exigir_divisao_ate, exigir_sem_reembolso
from apps.nucleo.historico import mudancas, retrato

CAMPOS = (
    "descricao", "categoria", "tipo", "previsto", "vencimento", "forma", "responsabilidade",
    "observacoes",
)  # fmt: skip


def _travar(usuario, pk: int) -> Despesa:
    """Trava a despesa e só depois soma, para dois pagamentos simultâneos não se perderem."""
    Despesa.objects.select_for_update().get(usuario=usuario, pk=pk)
    return Despesa.objects.do_usuario(usuario).com_total().get(pk=pk)


@transaction.atomic
def criar(usuario, dados: dict, *, chave: UUID, paga: dict | None, ip: str) -> Despesa:
    caixa.usar_chave(usuario, chave)
    despesa = Despesa.objects.create(usuario=usuario, **{c: dados[c] for c in CAMPOS})
    registrar(
        "despesa.criada", usuario=usuario, objeto=despesa, depois=retrato(despesa, CAMPOS), ip=ip
    )
    if paga:
        _pagar(_travar(usuario, despesa.pk), quitar=False, ip=ip, **paga)
    return despesa


@transaction.atomic
def editar(usuario, pk: int, dados: dict, ip: str) -> Despesa:
    despesa = _travar(usuario, pk)
    if despesa.cancelada_em:
        raise OperacaoInvalida("Uma despesa cancelada não pode ser alterada.")
    exigir_divisao_ate(despesa, dados["previsto"])
    antes = retrato(despesa, CAMPOS)
    for campo in CAMPOS:
        setattr(despesa, campo, dados[campo])
    despesa.save(update_fields=CAMPOS)
    if diferencas := mudancas(antes, retrato(despesa, CAMPOS)):
        registrar("despesa.alterada", usuario=usuario, objeto=despesa, ip=ip, **diferencas)
    return despesa


def _pagar(
    despesa: Despesa, *, valor: int, data: date, forma: str, quitar: bool, ip: str
) -> Pagamento:
    """Regra B: só gera economia quando o usuário declara a conta quitada pelo valor menor."""
    if despesa.cancelada_em:
        raise OperacaoInvalida("Esta despesa está cancelada.")
    if despesa.restante == 0:
        raise OperacaoInvalida("Esta despesa já está paga.")
    if valor < despesa.restante and quitar:
        despesa.quitada = True
        despesa.save(update_fields=["quitada"])
    movimento = caixa.lancar(
        despesa.usuario, data=data, valor=-valor, forma=forma, descricao=despesa.descricao
    )
    pagamento = Pagamento.objects.create(
        usuario=despesa.usuario, despesa=despesa, movimento=movimento, valor=valor, data=data
    )
    registrar(
        "despesa.paga",
        usuario=despesa.usuario,
        objeto=despesa,
        depois={"valor": valor, "data": data.isoformat(), "forma": forma, "quitada": quitar},
        ip=ip,
    )
    return pagamento


@transaction.atomic
def pagar(usuario, pk: int, *, chave: UUID, **dados) -> Pagamento:
    caixa.usar_chave(usuario, chave)
    return _pagar(_travar(usuario, pk), **dados)


def _estornar(pagamento: Pagamento, ip: str) -> None:
    caixa.estornar(pagamento.movimento)
    pagamento.estornado = True
    pagamento.save(update_fields=["estornado"])
    registrar(
        "despesa.pagamento_estornado",
        usuario=pagamento.usuario,
        objeto=pagamento.despesa,
        antes={"valor": pagamento.valor, "data": pagamento.data.isoformat()},
        ip=ip,
    )


@transaction.atomic
def estornar_pagamento(usuario, pk: int, ip: str) -> Despesa:
    despesa_id = Pagamento.objects.do_usuario(usuario).values_list("despesa", flat=True).get(pk=pk)
    despesa = _travar(usuario, despesa_id)
    pagamento = Pagamento.objects.select_related("movimento").get(pk=pk)
    if pagamento.estornado:
        raise OperacaoInvalida("Este pagamento já foi estornado.")
    _estornar(pagamento, ip)
    if despesa.quitada:
        despesa.quitada = False
        despesa.save(update_fields=["quitada"])
    return despesa


@transaction.atomic
def cancelar(usuario, pk: int, ip: str) -> None:
    despesa = _travar(usuario, pk)
    if despesa.cancelada_em:
        raise OperacaoInvalida("Esta despesa já está cancelada.")
    exigir_sem_reembolso(despesa)
    for pagamento in despesa.pagamentos.filter(estornado=False).select_related("movimento"):
        _estornar(pagamento, ip)
    despesa.cancelada_em = timezone.now()
    despesa.save(update_fields=["cancelada_em"])
    registrar("despesa.cancelada", usuario=usuario, objeto=despesa, ip=ip)


@transaction.atomic
def excluir(usuario, pk: int, ip: str) -> None:
    despesa = _travar(usuario, pk)
    reembolsada = despesa.divisoes.filter(reembolsos__isnull=False).exists()
    if despesa.pagamentos.exists() or despesa.comprovante_set.exists() or reembolsada:
        raise OperacaoInvalida("Esta despesa tem histórico. Cancele em vez de excluir.")
    registrar(
        "despesa.excluida", usuario=usuario, objeto=despesa, antes=retrato(despesa, CAMPOS), ip=ip
    )
    despesa.delete()
