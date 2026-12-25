"""Grava o que o Mercado Pago respondeu. Nada daqui usa o conteúdo de um aviso recebido."""

import logging
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.assinaturas import planos, prazos
from apps.assinaturas.models import Assinatura, PagamentoAssinatura
from apps.auditoria.servicos import registrar
from apps.contas.models import Usuario
from apps.nucleo.isolamento import como_usuario
from apps.nucleo.tempo import hoje

registro = logging.getLogger(__name__)
REFERENCIA = re.compile(r"([ma])-((\d{1,18})-[a-z]{24})")
PLANOS = {"m": planos.MENSAL, "a": planos.ANUAL}


def referencia(assinatura: Assinatura, plano: str) -> str:
    return f"{plano[0]}-{assinatura.referencia}"


def reconhecer(texto: object) -> tuple[Usuario, str] | None:
    """A conta e o plano de uma referência. O sorteio confere por inteiro, não só o número."""
    achado = REFERENCIA.fullmatch(str(texto or ""))
    if not achado:
        return None
    usuario = Usuario.objects.filter(pk=int(achado[3])).first()
    if usuario is None:
        return None
    with como_usuario(usuario.pk):
        existe = Assinatura.objects.filter(usuario=usuario, referencia=achado[2]).exists()
    return (usuario, PLANOS[achado[1]]) if existe else None


def _travada(usuario) -> Assinatura:
    return Assinatura.objects.select_for_update().get(usuario=usuario)


def guardar_mensal(usuario, dados: dict[str, Any]) -> str | None:
    """Devolve o número de uma assinatura repetida, que precisa ser cancelada."""
    numero, situacao = str(dados.get("id", "")), str(dados.get("status", ""))
    if situacao not in Assinatura.Mensal.values or not numero:
        return None
    with como_usuario(usuario.pk), transaction.atomic():
        assinatura = _travada(usuario)
        if dados.get("external_reference") != referencia(assinatura, planos.MENSAL):
            return None
        if numero != assinatura.mensal_numero:
            if situacao != Assinatura.Mensal.ATIVA:
                return None
            if assinatura.mensal_em_curso:
                return numero
        anterior = assinatura.mensal_situacao
        assinatura.mensal_numero, assinatura.mensal_situacao = numero, situacao
        if situacao == Assinatura.Mensal.ATIVA and assinatura.autorizada_em is None:
            assinatura.autorizada_em = hoje()
        assinatura.save(update_fields=["mensal_numero", "mensal_situacao", "autorizada_em"])
        if anterior != situacao:
            registrar(
                "assinatura.situacao", usuario=usuario, objeto=assinatura,
                antes={"situacao": anterior}, depois={"situacao": situacao},
            )  # fmt: skip
    return None


def _centavos(valor: object) -> int:
    try:
        return int(Decimal(str(valor)) * 100)
    except InvalidOperation, ValueError, OverflowError:
        return 0


def _data(valor: object) -> datetime | None:
    try:
        data = datetime.fromisoformat(str(valor))
    except ValueError:
        return None
    return data if timezone.is_aware(data) else None


def guardar_pagamento(usuario, plano: str, dados: dict[str, Any]) -> None:
    numero, situacao = str(dados.get("id", "")), str(dados.get("status", ""))[:20]
    with como_usuario(usuario.pk), transaction.atomic():
        assinatura = _travada(usuario)
        atual = PagamentoAssinatura.objects.filter(usuario=usuario, numero=numero).first()
        if atual and atual.situacao == situacao:
            return
        if atual:
            anterior, atual.situacao = atual.situacao, situacao
            atual.save(update_fields=["situacao"])
        else:
            aprovado, valor = (
                _data(dados.get("date_approved")),
                _centavos(dados.get("transaction_amount")),
            )
            if situacao not in PagamentoAssinatura.VALIDAS or not numero or aprovado is None:
                return
            if dados.get("currency_id") != "BRL" or valor not in planos.PRECOS[plano]:
                registro.error("Pagamento de assinatura com valor desconhecido: %s", numero)
                return
            anterior = ""
            atual = PagamentoAssinatura.objects.create(
                usuario=usuario, numero=numero, plano=plano, valor=valor,
                situacao=situacao, aprovado_em=aprovado,
            )  # fmt: skip
        prazos.recalcular(assinatura)
        registrar(
            "assinatura.pagamento", usuario=usuario, objeto=atual,
            antes={"situacao": anterior}, depois={"situacao": situacao, "valor": atual.valor},
        )  # fmt: skip
