"""Contratar, conferir e cancelar. As chamadas externas ficam sempre fora de transações."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, time, timedelta

from django.db import connection, transaction
from django.utils import timezone

from apps.assinaturas import mercadopago, planos, prazos, recibos
from apps.assinaturas.models import Assinatura, PagamentoAssinatura
from apps.auditoria.servicos import registrar
from apps.caixa.servicos import OperacaoInvalida
from apps.nucleo.isolamento import como_usuario

VALIDADE_DO_LINK = timedelta(days=1)
_TRAVA = 7_301_002


@contextmanager
def _uma_por_vez(usuario) -> Iterator[None]:
    """Dois cliques seguidos não podem criar duas assinaturas. A trava não prende transações."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s, %s)", [_TRAVA, usuario.pk])
        if not cursor.fetchone()[0]:
            raise OperacaoInvalida("Já há um pedido em andamento. Espere alguns segundos.")
    try:
        yield
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(%s, %s)", [_TRAVA, usuario.pk])


def _ler(usuario) -> Assinatura | None:
    with como_usuario(usuario.pk):
        return Assinatura.objects.filter(usuario=usuario).first()


def _gravar(usuario, **campos) -> None:
    with como_usuario(usuario.pk):
        Assinatura.objects.filter(usuario=usuario).update(**campos)


def _inicio(assinatura: Assinatura) -> str | None:
    """A primeira cobrança espera o fim do teste ou do que já foi pago."""
    dia = max(assinatura.teste_ate, assinatura.pago_ate or assinatura.teste_ate)
    quando = timezone.make_aware(datetime.combine(dia, time(12)))
    if quando <= timezone.now() + timedelta(hours=1):
        return None
    return quando.isoformat(timespec="milliseconds")


def assinar_mensal(usuario, email: str, volta: str) -> str:
    with _uma_por_vez(usuario):
        assinatura = prazos.obter(usuario)
        if assinatura.mensal_situacao == Assinatura.Mensal.PENDENTE:
            # Pode ter sido paga em outra aba, com o aviso ainda a caminho.
            recibos.guardar_mensal(usuario, mercadopago.ler_mensal(assinatura.mensal_numero))
            assinatura.refresh_from_db()
        if assinatura.mensal_situacao == Assinatura.Mensal.ATIVA:
            raise OperacaoInvalida("A assinatura mensal já está ativa.")
        if prazos.anual_em_vigor(assinatura):
            raise OperacaoInvalida("O plano anual ainda está valendo.")
        _cancelar(usuario, assinatura)
        numero, pagina = mercadopago.criar_mensal(
            referencia=recibos.referencia(assinatura, planos.MENSAL),
            email=email,
            centavos=planos.preco(planos.MENSAL),
            volta=volta,
            inicio=_inicio(assinatura),
        )
        _gravar(
            usuario, mensal_numero=numero, mensal_situacao=Assinatura.Mensal.PENDENTE,
            pedido_em=timezone.now(),
        )  # fmt: skip
        return pagina


def assinar_anual(usuario, volta: str) -> str:
    with _uma_por_vez(usuario):
        assinatura = prazos.obter(usuario)
        pagina = mercadopago.criar_anual(
            referencia=recibos.referencia(assinatura, planos.ANUAL),
            centavos=planos.preco(planos.ANUAL),
            volta=volta,
            ate=timezone.localtime(timezone.now() + VALIDADE_DO_LINK).isoformat(
                timespec="milliseconds"
            ),
        )
        _gravar(usuario, pedido_em=timezone.now())
        return pagina


def _cancelar(usuario, assinatura: Assinatura) -> bool:
    if not assinatura.mensal_aberta:
        return False
    mercadopago.cancelar_mensal(assinatura.mensal_numero)
    with como_usuario(usuario.pk), transaction.atomic():
        Assinatura.objects.filter(usuario=usuario).update(
            mensal_situacao=Assinatura.Mensal.CANCELADA
        )
        registrar("assinatura.cancelada", usuario=usuario, objeto=assinatura)
    return True


def encerrar_cobranca(usuario) -> bool:
    """Nenhuma cobrança nova depois daqui. Se o Mercado Pago não confirmar, levanta o erro."""
    assinatura = _ler(usuario)
    if assinatura is None or not assinatura.mensal_aberta:
        return False
    with _uma_por_vez(usuario):
        return _cancelar(usuario, assinatura)


def guardar_mensal(usuario, dados) -> None:
    repetida = recibos.guardar_mensal(usuario, dados)
    if repetida:
        mercadopago.cancelar_mensal(repetida)


def guardar_pagamento(usuario, plano: str, dados) -> None:
    recibos.guardar_pagamento(usuario, plano, dados)
    _evitar_cobranca_dupla(usuario)


def _evitar_cobranca_dupla(usuario) -> None:
    """Quem passou para o anual, ou teve a conta bloqueada, não segue pagando o mensal."""
    assinatura = _ler(usuario)
    if assinatura is None or not assinatura.mensal_aberta:
        return
    with como_usuario(usuario.pk):
        parar = not usuario.is_active or prazos.anual_em_vigor(assinatura)
    if parar:
        _cancelar(usuario, assinatura)


def _conferir_cobrancas(usuario, mensal: str) -> None:
    with como_usuario(usuario.pk):
        conhecidos = dict(
            PagamentoAssinatura.objects.filter(usuario=usuario).values_list("numero", "situacao")
        )
    try:
        cobrancas = mercadopago.cobrancas_da_mensal(mensal)
    except mercadopago.Recusado as erro:
        if erro.codigo != 404:
            raise
        return  # assinaturas antigas somem do Mercado Pago depois de um tempo
    for cobranca in cobrancas:
        pagamento = cobranca.get("payment") or {}
        numero = str(pagamento.get("id") or "")
        if numero and conhecidos.get(numero) != pagamento.get("status"):
            recibos.guardar_pagamento(usuario, planos.MENSAL, mercadopago.ler_pagamento(numero))


def conferir(usuario) -> None:
    """Pergunta tudo de novo ao Mercado Pago. Cobre um aviso que não chegou."""
    assinatura = _ler(usuario)
    if assinatura is None:
        return
    _gravar(usuario, conferida_em=timezone.now())
    if assinatura.mensal_aberta:
        guardar_mensal(usuario, mercadopago.ler_mensal(assinatura.mensal_numero))
    if assinatura.mensal_numero:
        # Também depois de cancelar: a última cobrança pode ter sido paga antes.
        _conferir_cobrancas(usuario, assinatura.mensal_numero)
    anual = recibos.referencia(assinatura, planos.ANUAL)
    for pagamento in mercadopago.pagamentos_da_referencia(anual):
        if pagamento.get("external_reference") == anual:
            recibos.guardar_pagamento(usuario, planos.ANUAL, pagamento)
    _evitar_cobranca_dupla(usuario)
