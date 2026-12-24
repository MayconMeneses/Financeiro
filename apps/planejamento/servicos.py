"""Plano de guardar do mês (regra F). Nada aqui movimenta dinheiro."""

from django.db import transaction

from apps.auditoria.servicos import registrar
from apps.caixa.servicos import OperacaoInvalida
from apps.dominio.guardar import falta_guardar, planejar
from apps.nucleo.tempo import hoje
from apps.painel.resumo import resumir
from apps.planejamento.models import AjusteGuardar, PlanoGuardar

Motivo = AjusteGuardar.Motivo


def _travar(usuario) -> PlanoGuardar:
    mes = hoje().replace(day=1)
    PlanoGuardar.objects.get_or_create(usuario=usuario, mes=mes)
    return PlanoGuardar.objects.select_for_update().get(usuario=usuario, mes=mes)


def _planejar(resumo: dict, plano: int) -> int:
    config = resumo["config"]
    return planejar(
        plano, resumo["livre"].total, config.meta_guardar, config.percentual_guardar,
        resumo["guardado_no_mes"],
    )  # fmt: skip


def _mudar(plano: PlanoGuardar, novo: int, sobra: int, motivo: str) -> None:
    AjusteGuardar.objects.create(
        usuario=plano.usuario, plano=plano, anterior=plano.valor, novo=novo, sobra=sobra,
        motivo=motivo,
    )  # fmt: skip
    plano.valor = novo
    plano.save(update_fields=["valor", "automatico"])


@transaction.atomic
def atualizar(usuario) -> dict:
    """Resumo da situação com o plano do mês já ajustado. Só grava se o valor mudou."""
    plano = _travar(usuario)
    resumo = resumir(usuario)
    if not resumo:
        return {}
    sobra = resumo["livre"].total
    if plano.automatico:
        novo = _planejar(resumo, plano.valor)
        if novo != plano.valor:
            _mudar(plano, novo, sobra, Motivo.AUTOMATICO)
    pela_sobra = _planejar(resumo, 0)
    a_guardar = falta_guardar(plano.valor, resumo["guardado_no_mes"])
    ultimo = plano.ajustes.first()
    return resumo | {
        "plano": plano,
        "a_guardar": a_guardar,
        "para_gastar": sobra - a_guardar,
        # Preenchido quando o plano foi feito com uma sobra maior que a de agora.
        "plano_pela_sobra": pela_sobra if plano.automatico and plano.valor > pela_sobra else None,
        "falta_no_plano": max(0, a_guardar - sobra),
        "ultimo_ajuste": ultimo,
        "plano_caiu": plano.automatico and ultimo is not None and ultimo.novo < ultimo.anterior,
    }


@transaction.atomic
def desfazer(usuario, ajuste_pk: int, ip: str) -> None:
    """Volta ao valor anterior e o mantém fixo no mês, até o automático ser religado."""
    plano = _travar(usuario)
    ultimo = plano.ajustes.first()
    if ultimo is None or ultimo.pk != ajuste_pk or ultimo.motivo == Motivo.DESFEITO:
        raise OperacaoInvalida("Só o último ajuste do mês pode ser desfeito.")
    plano.automatico = False
    _mudar(plano, ultimo.anterior, resumir(usuario)["livre"].total, Motivo.DESFEITO)
    depois = {"valor": plano.valor, "automatico": False}
    registrar("guardar.desfeito", usuario=usuario, objeto=plano, depois=depois, ip=ip)


@transaction.atomic
def religar(usuario, ip: str) -> None:
    plano = _travar(usuario)
    if plano.automatico:
        raise OperacaoInvalida("O ajuste automático já está ligado.")
    plano.automatico = True
    plano.save(update_fields=["automatico"])
    registrar("guardar.automatico", usuario=usuario, objeto=plano, ip=ip)


@transaction.atomic
def recalcular(usuario, ip: str) -> None:
    """Refaz a conta pela sobra de agora, como no começo do mês. Religa o automático."""
    plano = _travar(usuario)
    resumo = resumir(usuario)
    novo = _planejar(resumo, 0)
    plano.automatico = True
    if novo == plano.valor:
        plano.save(update_fields=["automatico"])
    else:
        _mudar(plano, novo, resumo["livre"].total, Motivo.RECALCULADO)
    registrar("guardar.recalculado", usuario=usuario, objeto=plano, depois={"valor": novo}, ip=ip)
