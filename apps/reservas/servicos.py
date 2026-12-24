"""Dinheiro virtual: continua no saldo e deixa de ser livre."""

from datetime import date
from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.auditoria.servicos import registrar
from apps.caixa import servicos as caixa
from apps.caixa.models import Configuracao
from apps.caixa.servicos import OperacaoInvalida
from apps.dominio.dinheiro import escrever_reais
from apps.dominio.reservas import distribuir
from apps.nucleo.historico import retrato
from apps.nucleo.tempo import hoje
from apps.reservas.consultas import Guardado, base_essencial, guardados, virtual
from apps.reservas.models import Alocacao, Cofre

CAMPOS = ("nome", "meta", "etapa", "prazo", "prioridade", "categoria", "observacoes")


def travar_sobra(usuario) -> int:
    """Trava quem mexe em dinheiro guardado e devolve a sobra depois das contas."""
    from apps.painel.resumo import resumir  # o resumo também lê as reservas

    if not Configuracao.objects.select_for_update().filter(usuario=usuario).exists():
        raise OperacaoInvalida("Informe antes o seu saldo.")
    return resumir(usuario)["livre"].total


@transaction.atomic
def salvar(usuario, pk: int | None, tipo: str, dados: dict, ip: str) -> Cofre:
    cofre = (
        Cofre.objects.select_for_update().get(usuario=usuario, pk=pk)
        if pk
        else Cofre(usuario=usuario, tipo=tipo)
    )
    antes = retrato(cofre, CAMPOS) if pk else None
    for campo, valor in dados.items():
        setattr(cofre, campo, valor)
    try:
        with transaction.atomic():
            cofre.save()
    except IntegrityError as erro:
        raise OperacaoInvalida("Já existe uma reserva ou um objetivo com esse nome.") from erro
    registrar(
        "cofre.alterado" if pk else "cofre.criado", usuario=usuario, objeto=cofre, antes=antes,
        depois=retrato(cofre, CAMPOS), ip=ip,
    )  # fmt: skip
    return cofre


def despesas_futuras(usuario, ip: str) -> Cofre:
    atual = Cofre.objects.do_usuario(usuario).filter(tipo=Cofre.Tipo.DESPESAS).first()
    if atual:
        return atual
    return salvar(usuario, None, Cofre.Tipo.DESPESAS, {"nome": "Despesas futuras"}, ip)


def alocar(cofre: Cofre, valor: int, motivo: str, data: date | None = None) -> Alocacao:
    """Chamar com a sobra já travada. Nunca deixa a finalidade negativa."""
    if cofre.arquivado_em:
        raise OperacaoInvalida(f"{cofre} está arquivado.")
    if valor < 0 and virtual(cofre) + valor < 0:
        raise OperacaoInvalida(
            f"{cofre} tem só {escrever_reais(virtual(cofre))} reservados no saldo."
        )
    return Alocacao.objects.create(
        usuario=cofre.usuario, cofre=cofre, valor=valor, data=data or hoje(), motivo=motivo[:120]
    )


def exigir_sobra(valor: int, sobra: int) -> None:
    if valor <= sobra:
        return
    if sobra <= 0:
        raise OperacaoInvalida("As contas já usam todo o saldo. Não há sobra para guardar agora.")
    raise OperacaoInvalida(f"A sobra depois das contas é de {escrever_reais(sobra)}.")


@transaction.atomic
def guardar(usuario, pk: int, *, chave: UUID, valor: int, ip: str) -> None:
    caixa.usar_chave(usuario, chave)
    sobra = travar_sobra(usuario)
    cofre = Cofre.objects.do_usuario(usuario).get(pk=pk)
    exigir_sobra(valor, sobra)
    alocar(cofre, valor, "Guardado por você")
    registrar("cofre.guardado", usuario=usuario, objeto=cofre, depois={"valor": valor}, ip=ip)


@transaction.atomic
def retirar(usuario, pk: int, *, chave: UUID, valor: int, motivo: str, ip: str) -> None:
    """O dinheiro nunca saiu do saldo: só volta a ser livre."""
    caixa.usar_chave(usuario, chave)
    travar_sobra(usuario)
    cofre = Cofre.objects.do_usuario(usuario).get(pk=pk)
    alocar(cofre, -valor, motivo)
    depois = {"valor": valor, "motivo": motivo}
    registrar("cofre.retirado", usuario=usuario, objeto=cofre, depois=depois, ip=ip)


@transaction.atomic
def arquivar(usuario, pk: int, ip: str) -> None:
    travar_sobra(usuario)
    cofre = Cofre.objects.do_usuario(usuario).get(pk=pk)
    if cofre.tipo != Cofre.Tipo.OBJETIVO or cofre.arquivado_em:
        raise OperacaoInvalida("Só um objetivo ativo pode ser arquivado.")
    if virtual(cofre):
        raise OperacaoInvalida("Retire antes o valor reservado neste objetivo.")
    if cofre.investimentos.filter(encerrado_em=None).exists():
        raise OperacaoInvalida("Há dinheiro separado ligado a este objetivo. Mude a ligação antes.")
    cofre.arquivado_em = timezone.now()
    cofre.save(update_fields=["arquivado_em"])
    registrar("cofre.arquivado", usuario=usuario, objeto=cofre, ip=ip)


def sugerir(usuario, valor: int) -> list[tuple[Guardado, int]]:
    """Divide o que falta guardar no mês. Não grava nada."""
    if valor <= 0:
        return []
    base = base_essencial(usuario)
    itens = {g.cofre.pk: g for g in guardados(usuario, base)}
    reserva = next((g for g in itens.values() if g.cofre.tipo == Cofre.Tipo.RESERVA), None)
    um_mes = max(0, (base.mensal or 0) - reserva.total) if reserva else 0
    objetivos = [
        (pk, g.falta_no_mes, g.restante)
        for pk, g in itens.items()
        if g.cofre.tipo == Cofre.Tipo.OBJETIVO
    ]
    partes = distribuir(
        valor, reserva.cofre.pk if reserva else None, um_mes,
        reserva.restante if reserva else 0, objetivos,
    )  # fmt: skip
    return [(itens[pk], parte) for pk, parte in partes]


def assinatura(partes: list[tuple[Guardado, int]]) -> str:
    return "|".join(f"{g.cofre.pk}:{g.total}:{valor}" for g, valor in partes)


@transaction.atomic
def aplicar_sugestao(usuario, *, visto: str, ip: str) -> int:
    """Recusa se os números mudaram desde que a pessoa viu a sugestão."""
    from apps.planejamento.servicos import atualizar

    sobra = travar_sobra(usuario)
    partes = sugerir(usuario, min(atualizar(usuario)["a_guardar"], sobra))
    if not partes or assinatura(partes) != visto:
        raise OperacaoInvalida("Os números mudaram. Confira a nova sugestão antes de aplicar.")
    for guardado, valor in partes:
        alocar(guardado.cofre, valor, "Sugestão aprovada por você")
    total = sum(valor for _, valor in partes)
    depois = {str(g.cofre.pk): valor for g, valor in partes}
    registrar("cofre.distribuido", usuario=usuario, objeto=partes[0][0].cofre, depois=depois, ip=ip)
    return total
