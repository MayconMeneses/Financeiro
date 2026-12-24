from datetime import date
from uuid import UUID

from django.db import IntegrityError, transaction

from apps.auditoria.servicos import registrar
from apps.caixa import servicos as caixa
from apps.caixa.servicos import OperacaoInvalida
from apps.cartoes.models import Compra
from apps.cartoes.servicos.faturas import travar_cartao
from apps.despesas import servicos as despesas
from apps.despesas.models import Despesa
from apps.familia.models import Divisao, Pessoa, Reembolso


@transaction.atomic
def salvar_pessoa(usuario, pk: int | None, *, nome: str, arquivada: bool, ip: str) -> Pessoa:
    pessoa = (
        Pessoa.objects.select_for_update().get(usuario=usuario, pk=pk)
        if pk
        else Pessoa(usuario=usuario)
    )
    pessoa.nome, pessoa.arquivada = nome, arquivada
    try:
        with transaction.atomic():
            pessoa.save()
    except IntegrityError as erro:
        raise OperacaoInvalida("Já existe uma pessoa com esse nome.") from erro
    operacao = "pessoa.alterada" if pk else "pessoa.criada"
    depois = {"nome": nome, "arquivada": arquivada}
    registrar(operacao, usuario=usuario, objeto=pessoa, depois=depois, ip=ip)
    return pessoa


def _travar_conta(usuario, alvo: str, pk: int) -> Despesa | Compra:
    """Mesma trava usada para pagar, editar e cancelar a conta."""
    if alvo == "despesa":
        return Despesa.objects.select_for_update().get(usuario=usuario, pk=pk)
    cartao = Compra.objects.do_usuario(usuario).values_list("cartao", flat=True).get(pk=pk)
    travar_cartao(usuario, cartao)
    return Compra.objects.get(usuario=usuario, pk=pk)


def _travar(usuario, pk: int) -> Divisao:
    divisao = Divisao.objects.do_usuario(usuario).get(pk=pk)
    alvo = "despesa" if divisao.despesa_id else "compra"
    _travar_conta(usuario, alvo, divisao.despesa_id or divisao.compra_id)
    divisao = Divisao.objects.do_usuario(usuario).filter(pk=pk).first()
    if divisao is None:
        raise OperacaoInvalida("Esta divisão foi removida.")
    return divisao


@transaction.atomic
def dividir(usuario, alvo: str, pk: int, *, pessoa: Pessoa, valor: int, ip: str) -> Divisao:
    """Grava ou atualiza a parte de uma pessoa em uma conta que o usuário pagou ou vai pagar."""
    conta = _travar_conta(usuario, alvo, pk)
    if conta.cancelada_em:
        raise OperacaoInvalida("Uma conta cancelada não pode ser dividida.")
    if conta.divisoes.filter(quem_pagou="pessoa").exists():
        raise OperacaoInvalida("Esta conta foi paga por outra pessoa e já vale só a sua parte.")
    total = conta.previsto if isinstance(conta, Despesa) else conta.valor_total
    atual = conta.divisoes.filter(pessoa=pessoa).first()
    outras = sum(d.valor for d in conta.divisoes.exclude(pessoa=pessoa))
    if outras + valor > total:
        raise OperacaoInvalida("A soma das partes passa do valor da conta.")
    if atual and valor < atual.recebido:
        raise OperacaoInvalida("Essa pessoa já reembolsou mais que isso.")
    antes = {"valor": atual.valor} if atual else None
    divisao = atual or Divisao(usuario=usuario, pessoa=pessoa, **{alvo: conta})
    divisao.valor = valor
    divisao.save()
    conta.responsabilidade = "familiar"
    conta.save(update_fields=["responsabilidade"])
    depois = {"pessoa": pessoa.pk, "valor": valor, alvo: conta.pk}
    registrar("divisao.gravada", usuario=usuario, objeto=divisao, antes=antes, depois=depois, ip=ip)
    return divisao


@transaction.atomic
def remover(usuario, pk: int, ip: str) -> None:
    divisao = _travar(usuario, pk)
    if divisao.quem_pagou == Divisao.QuemPagou.PESSOA:
        raise OperacaoInvalida("Para desfazer, cancele ou exclua a despesa.")
    if divisao.reembolsos.exists():
        raise OperacaoInvalida("Esta divisão tem histórico de reembolso e não pode ser removida.")
    antes = {"pessoa": divisao.pessoa_id, "valor": divisao.valor}
    registrar("divisao.removida", usuario=usuario, objeto=divisao, antes=antes, ip=ip)
    divisao.delete()


@transaction.atomic
def registrar_paga_por(
    usuario, dados: dict, *, pessoa: Pessoa, total: int, chave: UUID, ip: str
) -> Despesa:
    """Outra pessoa pagou. O saldo não muda; nasce uma despesa só com a parte do usuário."""
    if dados["previsto"] > total:
        raise OperacaoInvalida("A sua parte não pode passar do total da conta.")
    dados = dados | {"responsabilidade": "familiar"}
    despesa = despesas.criar(usuario, dados, chave=chave, paga=None, ip=ip)
    divisao = Divisao.objects.create(
        usuario=usuario, pessoa=pessoa, despesa=despesa, quem_pagou=Divisao.QuemPagou.PESSOA,
        valor=total - dados["previsto"],
    )  # fmt: skip
    depois = {"pessoa": pessoa.pk, "total": total, "minha_parte": dados["previsto"]}
    registrar("divisao.gravada", usuario=usuario, objeto=divisao, depois=depois, ip=ip)
    return despesa


@transaction.atomic
def receber(
    usuario, pk: int, *, chave: UUID, valor: int, data: date, forma: str, ip: str
) -> Reembolso:
    caixa.usar_chave(usuario, chave)
    divisao = _travar(usuario, pk)
    if valor > divisao.pendente:
        raise OperacaoInvalida("O valor passa do que ainda falta receber.")
    movimento = caixa.lancar(
        usuario, data=data, valor=valor, forma=forma, tipo="reembolso",
        descricao=f"Reembolso: {divisao.conta.descricao}"[:120],
    )  # fmt: skip
    reembolso = Reembolso.objects.create(
        usuario=usuario, divisao=divisao, movimento=movimento, valor=valor, data=data
    )
    depois = {"valor": valor, "data": data.isoformat(), "divisao": divisao.pk}
    registrar("reembolso.recebido", usuario=usuario, objeto=reembolso, depois=depois, ip=ip)
    return reembolso


@transaction.atomic
def estornar_reembolso(usuario, pk: int, ip: str) -> None:
    divisao_id = Reembolso.objects.do_usuario(usuario).values_list("divisao", flat=True).get(pk=pk)
    _travar(usuario, divisao_id)
    reembolso = Reembolso.objects.select_related("movimento").get(pk=pk)
    if reembolso.estornado:
        raise OperacaoInvalida("Este reembolso já foi estornado.")
    caixa.estornar(reembolso.movimento)
    reembolso.estornado = True
    reembolso.save(update_fields=["estornado"])
    antes = {"valor": reembolso.valor}
    registrar("reembolso.estornado", usuario=usuario, objeto=reembolso, antes=antes, ip=ip)
