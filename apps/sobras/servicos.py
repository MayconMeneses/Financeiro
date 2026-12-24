from uuid import UUID

from django.db import transaction
from django.utils import timezone

from apps.auditoria.servicos import registrar
from apps.caixa import servicos as caixa
from apps.caixa.servicos import OperacaoInvalida
from apps.despesas.models import Despesa
from apps.dominio.dinheiro import escrever_reais
from apps.investimentos import servicos as investimentos
from apps.investimentos.models import EventoInvestimento, Investimento
from apps.nucleo.tempo import hoje
from apps.reservas.models import Cofre
from apps.reservas.servicos import alocar, despesas_futuras, exigir_sobra, travar_sobra
from apps.sobras.models import Destinacao

Tipo = EventoInvestimento.Tipo


def _travar(usuario, despesa_pk: int) -> tuple[Despesa, int]:
    """Primeiro a despesa, como quem paga ou edita; depois a sobra."""
    Despesa.objects.select_for_update().get(usuario=usuario, pk=despesa_pk)
    sobra = travar_sobra(usuario)
    return Despesa.objects.do_usuario(usuario).com_total().get(pk=despesa_pk), sobra


@transaction.atomic
def destinar(
    usuario, despesa_pk: int, *, chave: UUID, valor: int, destino: str, ip: str
) -> Destinacao:
    """`destino`: 'livre', 'despesas', 'cofre:<id>' ou 'investimento:<id>'."""
    caixa.usar_chave(usuario, chave)
    despesa, sobra = _travar(usuario, despesa_pk)
    if not despesa.economia:
        raise OperacaoInvalida("Esta conta não tem economia para destinar.")
    if despesa.destinacoes.filter(desfeita_em=None).exists():
        raise OperacaoInvalida("A economia desta conta já foi destinada.")
    if valor > despesa.economia:
        raise OperacaoInvalida(f"A economia é de {escrever_reais(despesa.economia)}.")
    alocacao, evento = None, None
    motivo = f"Economia em {despesa.descricao}"
    alvo, _, pk = destino.partition(":")
    if alvo != "livre":
        exigir_sobra(valor, sobra)
    if alvo == "despesas":
        alocacao = alocar(despesas_futuras(usuario, ip), valor, motivo)
    elif alvo == "cofre":
        alocacao = alocar(Cofre.objects.do_usuario(usuario).get(pk=pk), valor, motivo)
    elif alvo == "investimento":
        investimento = Investimento.objects.do_usuario(usuario).get(pk=pk)
        evento = investimentos.registrar_evento(
            usuario, investimento.pk, Tipo.APLICACAO, valor=valor, data=hoje(),
            motivo=motivo[:120], ip=ip,
        )  # fmt: skip
    destinacao = Destinacao.objects.create(
        usuario=usuario, despesa=despesa, valor=valor, alocacao=alocacao, evento=evento, data=hoje()
    )
    depois = {"valor": valor, "destino": destinacao.destino, "economia": despesa.economia}
    registrar("sobra.destinada", usuario=usuario, objeto=despesa, depois=depois, ip=ip)
    return destinacao


def _ativa(usuario, pk: int) -> tuple[Destinacao, Despesa]:
    despesa_pk = Destinacao.objects.do_usuario(usuario).values_list("despesa", flat=True).get(pk=pk)
    despesa, _ = _travar(usuario, despesa_pk)
    destinacao = Destinacao.objects.do_usuario(usuario).get(pk=pk)
    if destinacao.desfeita_em:
        raise OperacaoInvalida("Esta destinação já foi desfeita.")
    return destinacao, despesa


@transaction.atomic
def desfazer(usuario, pk: int, ip: str) -> None:
    destinacao, despesa = _ativa(usuario, pk)
    if destinacao.alocacao:
        motivo = f"Destinação desfeita: {despesa.descricao}"
        alocar(destinacao.alocacao.cofre, -destinacao.valor, motivo)
    if destinacao.evento and destinacao.evento.valor == destinacao.valor:
        investimentos.estornar(usuario, destinacao.evento.pk, ip)
    elif destinacao.evento:  # já ajustada: sai só a parte que ainda é destino da economia
        investimentos.registrar_evento(
            usuario, destinacao.evento.investimento_id, Tipo.RESGATE, valor=destinacao.valor,
            data=hoje(), motivo=f"Destinação desfeita: {despesa.descricao}"[:120], ip=ip,
        )  # fmt: skip
    destinacao.desfeita_em = timezone.now()
    destinacao.save(update_fields=["desfeita_em"])
    antes = {"valor": destinacao.valor, "destino": destinacao.destino}
    registrar("sobra.desfeita", usuario=usuario, objeto=despesa, antes=antes, ip=ip)


@transaction.atomic
def ajustar(usuario, pk: int, *, devolver: bool, ip: str) -> None:
    """A economia diminuiu depois de destinada (regra 13).

    Devolver tira o excedente do destino; manter o transforma em depósito comum.
    """
    destinacao, despesa = _ativa(usuario, pk)
    excedente = max(0, destinacao.valor - despesa.economia)
    if not excedente:
        raise OperacaoInvalida("A destinação já cabe na economia desta conta.")
    if devolver:
        motivo = f"Economia corrigida: {despesa.descricao}"[:120]
        if destinacao.alocacao:
            alocar(destinacao.alocacao.cofre, -excedente, motivo)
        elif destinacao.evento:
            investimentos.registrar_evento(
                usuario, destinacao.evento.investimento_id, Tipo.RESGATE, valor=excedente,
                data=hoje(), motivo=motivo, ip=ip,
            )  # fmt: skip
    antes = {"valor": destinacao.valor}
    if despesa.economia:
        destinacao.valor = despesa.economia
    else:
        destinacao.desfeita_em = timezone.now()
    destinacao.save(update_fields=["valor", "desfeita_em"])
    depois = {"valor": despesa.economia, "devolvido": devolver}
    registrar("sobra.ajustada", usuario=usuario, objeto=despesa, antes=antes, depois=depois, ip=ip)
