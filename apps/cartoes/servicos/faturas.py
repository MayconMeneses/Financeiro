"""Cartões e faturas. Toda operação trava o cartão, porque o crédito atravessa faturas."""

from datetime import date
from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.auditoria.servicos import registrar
from apps.caixa import servicos as caixa
from apps.caixa.servicos import OperacaoInvalida
from apps.cartoes.consultas import competencia_atual, extrato_de
from apps.cartoes.models import Ajuste, Cartao, Fatura, PagamentoFatura
from apps.dominio.datas import somar_meses
from apps.dominio.faturas import datas_da_fatura
from apps.nucleo.historico import mudancas, retrato
from apps.nucleo.tempo import hoje

CAMPOS = (
    "nome", "instituicao", "bandeira", "limite", "limite_disponivel", "dia_fechamento",
    "dia_vencimento", "arquivado", "observacoes",
)  # fmt: skip
INICIAIS = (("Inter", "Banco Inter", 24, 1), ("Nubank", "Nubank", 1, 7))


def travar_cartao(usuario, pk: int) -> Cartao:
    return Cartao.objects.select_for_update().get(usuario=usuario, pk=pk)


def criar_iniciais(usuario, ip: str) -> None:
    for nome, instituicao, fechamento, vencimento in INICIAIS:
        if not Cartao.objects.do_usuario(usuario).filter(nome=nome).exists():
            dados = dict.fromkeys(("bandeira", "observacoes"), "") | {
                "nome": nome, "instituicao": instituicao, "limite": None,
                "limite_disponivel": None, "dia_fechamento": fechamento,
                "dia_vencimento": vencimento, "arquivado": False,
            }  # fmt: skip
            salvar_cartao(usuario, None, dados, ip)


@transaction.atomic
def salvar_cartao(usuario, pk: int | None, dados: dict, ip: str) -> Cartao:
    """Mudar os dias só afeta faturas ainda abertas."""
    cartao = travar_cartao(usuario, pk) if pk else Cartao(usuario=usuario)
    antes = retrato(cartao, CAMPOS) if pk else None
    for campo in CAMPOS:
        setattr(cartao, campo, dados[campo])
    try:
        with transaction.atomic():
            cartao.save()
    except IntegrityError as erro:
        raise OperacaoInvalida("Já existe um cartão com este nome.") from erro
    agora = retrato(cartao, CAMPOS)
    diferencas = mudancas(antes, agora) if antes else {"depois": agora}
    if antes and {"dia_fechamento", "dia_vencimento"} & diferencas.get("depois", {}).keys():
        for fatura in cartao.faturas.filter(fechamento__gt=hoje()):
            fatura.fechamento, fatura.vencimento = datas_da_fatura(
                fatura.competencia, cartao.dia_fechamento, cartao.dia_vencimento
            )
            fatura.save(update_fields=["fechamento", "vencimento"])
    if diferencas:
        operacao = "cartao.alterado" if antes else "cartao.criado"
        registrar(operacao, usuario=usuario, objeto=cartao, ip=ip, **diferencas)
    return cartao


def obter_fatura(cartao: Cartao, competencia: date) -> Fatura:
    fechamento, vencimento = datas_da_fatura(
        competencia, cartao.dia_fechamento, cartao.dia_vencimento
    )
    fatura, _ = Fatura.objects.get_or_create(
        cartao=cartao,
        competencia=competencia,
        defaults={
            "usuario": cartao.usuario, "fechamento": fechamento, "vencimento": vencimento,
        },
    )  # fmt: skip
    return fatura


def fatura_na_data(cartao: Cartao, data: date) -> Fatura:
    """Fatura que recebe um lançamento feito nesta data."""
    fechamentos = dict(cartao.faturas.values_list("competencia", "fechamento"))
    return obter_fatura(cartao, competencia_atual(cartao, fechamentos, data))


def exigir_nao_quitada(fatura: Fatura) -> None:
    """Mudar uma fatura fechada e paga deixaria o pagamento registrado incoerente."""
    if fatura.fechamento <= hoje() and extrato_de(fatura).quitada:
        raise OperacaoInvalida(
            f"A fatura que venceu em {fatura.vencimento:%d/%m/%Y} já está paga. "
            "Para mudá-la, estorne o pagamento dela antes."
        )


@transaction.atomic
def pagar(
    usuario, pk: int, *, chave: UUID, valor: int, data: date, forma: str, ip: str
) -> PagamentoFatura:
    caixa.usar_chave(usuario, chave)
    fatura = _travar_fatura(usuario, pk)
    restante = extrato_de(fatura).restante
    if restante == 0:
        raise OperacaoInvalida("Esta fatura não tem valor a pagar.")
    if valor > restante:
        raise OperacaoInvalida(
            "O valor passa do que falta nesta fatura. Se o banco cobra mais, "
            "inclua antes a diferença como compras não detalhadas ou juros."
        )
    movimento = caixa.lancar(
        usuario, data=data, valor=-valor, forma=forma, descricao=f"Fatura {fatura.cartao.nome}"
    )
    pagamento = PagamentoFatura.objects.create(
        usuario=usuario, fatura=fatura, movimento=movimento, valor=valor, data=data
    )
    depois = {"valor": valor, "data": data.isoformat(), "forma": forma}
    registrar("fatura.paga", usuario=usuario, objeto=fatura, depois=depois, ip=ip)
    return pagamento


def _travar_fatura(usuario, pk: int) -> Fatura:
    cartao_id = Fatura.objects.do_usuario(usuario).values_list("cartao", flat=True).get(pk=pk)
    travar_cartao(usuario, cartao_id)
    return Fatura.objects.select_related("cartao", "usuario").get(pk=pk)


@transaction.atomic
def estornar_pagamento(usuario, pk: int, ip: str) -> None:
    fatura_id = (
        PagamentoFatura.objects.do_usuario(usuario).values_list("fatura", flat=True).get(pk=pk)
    )
    fatura = _travar_fatura(usuario, fatura_id)
    pagamento = PagamentoFatura.objects.select_related("movimento").get(pk=pk)
    if pagamento.estornado:
        raise OperacaoInvalida("Este pagamento já foi estornado.")
    caixa.estornar(pagamento.movimento)
    pagamento.estornado = True
    pagamento.save(update_fields=["estornado"])
    antes = {"valor": pagamento.valor, "data": pagamento.data.isoformat()}
    registrar("fatura.pagamento_estornado", usuario=usuario, objeto=fatura, antes=antes, ip=ip)


@transaction.atomic
def ajustar(
    usuario, pk: int, *, chave: UUID, tipo: str, valor: int, descricao: str, ip: str
) -> Ajuste:
    """Valor não detalhado, encargo ou crédito, sempre informado pelo usuário."""
    caixa.usar_chave(usuario, chave)
    fatura = _travar_fatura(usuario, pk)
    exigir_nao_quitada(fatura)
    ajuste = Ajuste.objects.create(
        usuario=usuario,
        fatura=fatura,
        tipo=tipo,
        valor=-valor if tipo == Ajuste.Tipo.CREDITO else valor,
        descricao=descricao or Ajuste.Tipo(tipo).label,
        data=hoje(),
    )
    depois = {"tipo": tipo, "valor": ajuste.valor}
    registrar("fatura.ajustada", usuario=usuario, objeto=fatura, depois=depois, ip=ip)
    return ajuste


@transaction.atomic
def remover_ajuste(usuario, pk: int, ip: str) -> None:
    fatura_id = Ajuste.objects.do_usuario(usuario).values_list("fatura", flat=True).get(pk=pk)
    fatura = _travar_fatura(usuario, fatura_id)
    ajuste = Ajuste.objects.get(pk=pk)
    if ajuste.removido_em:
        raise OperacaoInvalida("Este lançamento já foi removido.")
    if ajuste.antecipacao_id:
        raise OperacaoInvalida("Para remover, desfaça a antecipação na página da compra.")
    exigir_nao_quitada(fatura)
    ajuste.removido_em = timezone.now()
    ajuste.save(update_fields=["removido_em"])
    antes = {"tipo": ajuste.tipo, "valor": ajuste.valor}
    registrar("fatura.ajuste_removido", usuario=usuario, objeto=fatura, antes=antes, ip=ip)


def preparar(usuario) -> None:
    """Garante a fatura atual de cada cartão em uso, e a que fechou e ainda não venceu."""
    dia = hoje()
    for cartao in Cartao.objects.do_usuario(usuario).filter(arquivado=False):
        atual = fatura_na_data(cartao, dia)
        anterior = somar_meses(atual.competencia, -1)
        _, vencimento = datas_da_fatura(anterior, cartao.dia_fechamento, cartao.dia_vencimento)
        if vencimento >= dia:
            obter_fatura(cartao, anterior)
