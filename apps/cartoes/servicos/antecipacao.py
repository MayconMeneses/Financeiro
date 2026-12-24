"""Antecipar parcelas. Simular não grava nada; confirmar refaz as contas dentro da trava."""

from datetime import date
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from apps.auditoria.servicos import registrar
from apps.caixa import servicos as caixa
from apps.caixa.servicos import OperacaoInvalida
from apps.cartoes.consultas import extratos
from apps.cartoes.models import Ajuste, Antecipacao, Compra, Parcela
from apps.cartoes.servicos.compras import _travar
from apps.cartoes.servicos.faturas import exigir_nao_quitada, fatura_na_data
from apps.nucleo.tempo import hoje


def antecipaveis(compra: Compra) -> list[Parcela]:
    """Parcela em fatura fechada ou já paga não pode mais ser antecipada."""
    quitadas = [e.fatura.pk for e in extratos(compra.usuario, compra.cartao) if e.quitada]
    livres = compra.parcelas.filter(antecipacao=None, fatura__fechamento__gt=hoje())
    return list(livres.exclude(fatura__in=quitadas).select_related("fatura"))


def _escolher(compra: Compra, numeros: list[int]) -> list[Parcela]:
    escolhidas = [p for p in antecipaveis(compra) if p.numero in set(numeros)]
    if not escolhidas or len(escolhidas) != len(set(numeros)):
        raise OperacaoInvalida("Uma das parcelas escolhidas não pode mais ser antecipada.")
    return escolhidas


@transaction.atomic
def confirmar(
    usuario, pk: int, *, chave: UUID, numeros: list[int], valor: int, consultado_em: date,
    data: date, forma: str | None, ip: str,
) -> Antecipacao:  # fmt: skip
    """Com `forma`, o dinheiro sai na hora. Sem ela, o valor entra na fatura atual."""
    caixa.usar_chave(usuario, chave)
    compra = _travar(usuario, pk)
    parcelas = _escolher(compra, numeros)
    descricao = f"Antecipação: {compra.descricao}"[:120]
    antecipacao = Antecipacao.objects.create(
        usuario=usuario,
        compra=compra,
        numeros=[p.numero for p in parcelas],
        nominal=sum(p.valor for p in parcelas),
        valor=valor,
        consultado_em=consultado_em,
        data=data,
        movimento=caixa.lancar(usuario, data=data, valor=-valor, forma=forma, descricao=descricao)
        if forma
        else None,
    )
    if not forma:
        Ajuste.objects.create(
            usuario=usuario,
            fatura=fatura_na_data(compra.cartao, hoje()),
            tipo=Ajuste.Tipo.ANTECIPACAO,
            valor=valor,
            descricao=descricao,
            antecipacao=antecipacao,
            data=data,
        )
    Parcela.objects.filter(pk__in=[p.pk for p in parcelas]).update(antecipacao=antecipacao)
    depois = {
        "parcelas": antecipacao.numeros, "nominal": antecipacao.nominal, "valor": valor,
        "consultado_em": consultado_em.isoformat(), "na_hora": bool(forma),
    }  # fmt: skip
    registrar("compra.antecipada", usuario=usuario, objeto=compra, depois=depois, ip=ip)
    return antecipacao


@transaction.atomic
def desfazer(usuario, pk: int, ip: str) -> None:
    """Correção de registro errado: devolve as parcelas e anula a saída."""
    compra_id = Antecipacao.objects.do_usuario(usuario).values_list("compra", flat=True).get(pk=pk)
    compra = _travar(usuario, compra_id)
    antecipacao = Antecipacao.objects.select_related("movimento").get(pk=pk)
    if antecipacao.desfeita_em:
        raise OperacaoInvalida("Esta antecipação já foi desfeita.")
    parcelas = antecipacao.parcelas.select_related("fatura__cartao", "fatura__usuario")
    for parcela in parcelas:
        exigir_nao_quitada(parcela.fatura)
    ajuste = Ajuste.objects.filter(antecipacao=antecipacao, removido_em=None).first()
    if ajuste:
        exigir_nao_quitada(ajuste.fatura)
        ajuste.removido_em = timezone.now()
        ajuste.save(update_fields=["removido_em"])
    if antecipacao.movimento:
        caixa.estornar(antecipacao.movimento)
    antecipacao.parcelas.update(antecipacao=None)
    antecipacao.desfeita_em = timezone.now()
    antecipacao.save(update_fields=["desfeita_em"])
    antes = {"parcelas": antecipacao.numeros, "valor": antecipacao.valor}
    registrar("compra.antecipacao_desfeita", usuario=usuario, objeto=compra, antes=antes, ip=ip)
