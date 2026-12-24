"""Dinheiro separado de verdade. O sistema só registra o que você já fez no banco."""

from datetime import date
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from apps.auditoria.servicos import registrar
from apps.caixa import servicos as caixa
from apps.caixa.models import Movimento
from apps.caixa.servicos import OperacaoInvalida
from apps.dominio.dinheiro import escrever_reais
from apps.investimentos.models import EventoInvestimento, Investimento
from apps.nucleo.historico import retrato
from apps.reservas.consultas import virtual
from apps.reservas.servicos import alocar, travar_sobra

Tipo = EventoInvestimento.Tipo
CAMPOS = ("nome", "instituicao", "tipo", "liquidez", "cofre", "observacoes")


class AcimaDaSobra(OperacaoInvalida):
    """O valor compromete as contas: a pessoa precisa confirmar que já fez a transferência."""


def _travar(usuario, pk: int) -> Investimento:
    investimento = Investimento.objects.do_usuario(usuario).get(pk=pk)
    if investimento.encerrado_em:
        raise OperacaoInvalida("Este investimento está encerrado.")
    return investimento


@transaction.atomic
def criar(
    usuario, dados: dict, *, chave: UUID, ja_existia: bool, valor: int, data: date, forma: str,
    do_reservado: bool, ciente: bool, ip: str,
) -> Investimento:  # fmt: skip
    caixa.usar_chave(usuario, chave)
    investimento = Investimento.objects.create(usuario=usuario, **dados)
    registrar(
        "investimento.criado", usuario=usuario, objeto=investimento,
        depois=retrato(investimento, CAMPOS), ip=ip,
    )  # fmt: skip
    registrar_evento(
        usuario, investimento.pk, Tipo.EXISTENTE if ja_existia else Tipo.APLICACAO, valor=valor,
        data=data, forma=forma, reservado=do_reservado, ciente=ciente, ip=ip,
    )  # fmt: skip
    return investimento


@transaction.atomic
def editar(usuario, pk: int, dados: dict, ip: str) -> None:
    travar_sobra(usuario)
    investimento = _travar(usuario, pk)
    antes = retrato(investimento, CAMPOS)
    for campo in CAMPOS:
        setattr(investimento, campo, dados[campo])
    investimento.save()
    depois = retrato(investimento, CAMPOS)
    if antes != depois:
        registrar(
            "investimento.alterado", usuario=usuario, objeto=investimento, antes=antes,
            depois=depois, ip=ip,
        )  # fmt: skip


@transaction.atomic
def registrar_evento(
    usuario, pk: int, tipo: str, *, valor: int, data: date, forma: str = "transferencia",
    motivo: str = "", reservado: bool = False, ciente: bool = False, chave: UUID | None = None,
    ip: str,
) -> EventoInvestimento:  # fmt: skip
    """`valor` é sempre positivo; na atualização, é o saldo novo.

    `reservado`: na aplicação, usa o que está reservado no saldo para a mesma finalidade; no
    resgate, devolve para lá em vez de deixar livre.
    """
    if chave:
        caixa.usar_chave(usuario, chave)
    sobra = travar_sobra(usuario)
    investimento = _travar(usuario, pk)
    ultimo = investimento.ultimo
    if ultimo and data < ultimo.data:
        raise OperacaoInvalida(f"O último registro é de {ultimo.data:%d/%m/%Y}. Siga a ordem.")
    config = caixa.configuracao(usuario)
    if tipo in (Tipo.APLICACAO, Tipo.RESGATE) and config and data < config.data_inicial:
        raise OperacaoInvalida(
            f"Seu saldo começa em {config.data_inicial:%d/%m/%Y}. Antes disso, cadastre o "
            "investimento como valor que já existia."
        )
    if reservado and investimento.cofre is None:
        raise OperacaoInvalida("Este investimento não está ligado a uma reserva ou objetivo.")
    movimento, alocacao, efeito = None, None, valor
    if tipo == Tipo.APLICACAO:
        baixa = min(valor, virtual(investimento.cofre)) if reservado and investimento.cofre else 0
        if valor - baixa > max(0, sobra) and not ciente:
            raise AcimaDaSobra(
                f"Isso passa da sobra depois das contas ({escrever_reais(max(0, sobra))}). "
                "Se já transferiu no banco, confirme abaixo."
            )
        if baixa and investimento.cofre:
            alocacao = alocar(investimento.cofre, -baixa, f"Separado em {investimento}", data)
        movimento = _lancar(investimento, -valor, data, forma, Movimento.Tipo.APLICACAO)
    elif tipo == Tipo.RESGATE:
        if valor > investimento.saldo:
            raise OperacaoInvalida(
                f"O saldo informado é de {escrever_reais(investimento.saldo)}. Atualize-o antes."
            )
        efeito = -valor
        movimento = _lancar(investimento, valor, data, forma, Movimento.Tipo.RESGATE)
        if reservado and investimento.cofre:
            alocacao = alocar(investimento.cofre, valor, f"Resgatado de {investimento}", data)
    elif tipo == Tipo.ATUALIZACAO:
        efeito = valor - investimento.saldo
    evento = EventoInvestimento.objects.create(
        usuario=usuario, investimento=investimento, tipo=tipo, valor=efeito, data=data,
        motivo=motivo, movimento=movimento, alocacao=alocacao,
    )  # fmt: skip
    depois = {"tipo": str(tipo), "valor": valor, "data": data.isoformat()}
    registrar("investimento.evento", usuario=usuario, objeto=investimento, depois=depois, ip=ip)
    return evento


def _lancar(investimento: Investimento, valor: int, data: date, forma: str, tipo: str) -> Movimento:
    verbo = "Aplicação em" if valor < 0 else "Resgate de"
    return caixa.lancar(
        investimento.usuario, data=data, valor=valor, forma=forma, tipo=tipo,
        descricao=f"{verbo} {investimento}"[:120],
    )  # fmt: skip


@transaction.atomic
def estornar(usuario, evento_pk: int, ip: str) -> None:
    """Só o último: os registros seguintes foram informados contando com ele."""
    travar_sobra(usuario)
    evento = EventoInvestimento.objects.do_usuario(usuario).get(pk=evento_pk)
    investimento = _travar(usuario, evento.investimento_id)
    if investimento.ultimo != evento:
        raise OperacaoInvalida("Só o último registro do investimento pode ser estornado.")
    if evento.alocacao:
        original = evento.alocacao
        alocar(original.cofre, -original.valor, f"Estorno em {investimento}", original.data)
    if evento.movimento:
        caixa.estornar(evento.movimento)
    evento.estornado = True
    evento.save(update_fields=["estornado"])
    usuario.destinacao_set.filter(evento=evento, desfeita_em=None).update(
        desfeita_em=timezone.now()
    )
    antes = {"tipo": evento.tipo, "valor": evento.valor}
    registrar("investimento.estornado", usuario=usuario, objeto=investimento, antes=antes, ip=ip)


@transaction.atomic
def encerrar(usuario, pk: int, ip: str) -> None:
    travar_sobra(usuario)
    investimento = _travar(usuario, pk)
    if investimento.saldo:
        raise OperacaoInvalida("Registre o resgate ou atualize o saldo para zero antes.")
    investimento.encerrado_em = timezone.now()
    investimento.save(update_fields=["encerrado_em"])
    registrar("investimento.encerrado", usuario=usuario, objeto=investimento, ip=ip)
