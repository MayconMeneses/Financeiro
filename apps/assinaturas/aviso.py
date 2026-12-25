"""Avisos do Mercado Pago. O aviso só diz o que olhar: os dados vêm sempre da consulta."""

import hashlib
import hmac
import json
import logging

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.http import Http404, HttpResponse
from django.utils.crypto import constant_time_compare
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from apps.assinaturas import mercadopago, planos, recibos, servicos
from apps.caixa.servicos import OperacaoInvalida

registro = logging.getLogger(__name__)
TAMANHO_MAXIMO = 20_000


def assinatura_confere(cabecalho: str, requisicao: str, numero: str) -> bool:
    partes = dict(p.strip().split("=", 1) for p in cabecalho.split(",") if "=" in p)
    momento, recebida = partes.get("ts", ""), partes.get("v1", "")
    if not (momento and recebida and requisicao and numero):
        return False
    # A documentação pede letras minúsculas quando o número tem letras.
    texto = f"id:{numero.lower()};request-id:{requisicao};ts:{momento};"
    certa = hmac.new(settings.MP_SEGREDO.encode(), texto.encode(), hashlib.sha256).hexdigest()
    return constant_time_compare(certa, recebida)


def _tipo(request) -> str:
    tipo = request.GET.get("type") or request.GET.get("topic")
    if tipo:
        return tipo
    try:
        corpo = json.loads(request.body[:TAMANHO_MAXIMO])
    except ValueError:
        return ""
    return str(corpo.get("type", "")) if isinstance(corpo, dict) else ""


def tratar(tipo: str, numero: str) -> None:
    if tipo == "subscription_preapproval":
        dados = mercadopago.ler_mensal(numero)
        achado = recibos.reconhecer(dados.get("external_reference"))
        if achado and achado[1] == planos.MENSAL:
            servicos.guardar_mensal(achado[0], dados)
    elif tipo == "subscription_authorized_payment":
        cobranca = mercadopago.ler_cobranca(numero)
        pagamento = str((cobranca.get("payment") or {}).get("id") or "")
        # A referência vem da assinatura: a da cobrança pode faltar.
        mensal = mercadopago.ler_mensal(str(cobranca.get("preapproval_id") or ""))
        achado = recibos.reconhecer(mensal.get("external_reference"))
        if pagamento and achado and achado[1] == planos.MENSAL:
            servicos.guardar_mensal(achado[0], mensal)
            dados = mercadopago.ler_pagamento(pagamento)
            servicos.guardar_pagamento(achado[0], planos.MENSAL, dados)
    elif tipo == "payment":
        dados = mercadopago.ler_pagamento(numero)
        achado = recibos.reconhecer(dados.get("external_reference"))
        if achado:
            servicos.guardar_pagamento(*achado, dados)


@csrf_exempt
@login_not_required
@require_POST
def receber(request):
    if not settings.COBRANCA_LIGADA:
        raise Http404
    numero = request.GET.get("data.id", "")
    cabecalho = request.headers.get("x-signature", "")
    if not assinatura_confere(cabecalho, request.headers.get("x-request-id", ""), numero):
        return HttpResponse(status=401)
    try:
        tratar(_tipo(request), numero)
    except mercadopago.Recusado as erro:
        if erro.codigo != 404:
            registro.error("Aviso de pagamento não conferido: %s", erro)
            return HttpResponse(status=503)
    except (mercadopago.Indisponivel, OperacaoInvalida) as erro:
        # Sem o 200, o Mercado Pago manda o aviso de novo.
        registro.error("Aviso de pagamento não conferido: %s", erro)
        return HttpResponse(status=503)
    return HttpResponse(status=200)
