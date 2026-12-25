"""Única saída para o Mercado Pago. Nenhuma função daqui deve rodar dentro de uma transação."""

import http.client
import json
import re
import urllib.error
import urllib.request
import uuid
from typing import Any
from urllib.parse import quote, urlencode, urlsplit

from django.conf import settings

ENDERECO = "https://api.mercadopago.com"
ESPERA = 8
TAMANHO_MAXIMO = 2_000_000
NUMERO = re.compile(r"[A-Za-z0-9-]{1,64}")
CASAS = ("mercadopago.com.br", "mercadopago.com")


class Indisponivel(Exception):
    """Sem resposta útil. A mensagem nunca leva o corpo recebido, que pode ter dados pessoais."""


class Recusado(Indisponivel):
    """O Mercado Pago respondeu e não aceitou o pedido."""

    def __init__(self, codigo: int):
        super().__init__(f"HTTP {codigo}")
        self.codigo = codigo


class SemDesvio(urllib.request.HTTPRedirectHandler):
    """Seguir um desvio levaria a chave de acesso para outro endereço."""

    def redirect_request(self, *args, **kwargs):
        return None


_abrir = urllib.request.build_opener(SemDesvio).open


def _pedir(metodo: str, caminho: str, corpo: dict[str, Any] | None = None) -> dict[str, Any]:
    if not settings.COBRANCA_LIGADA:
        raise Indisponivel("cobrança desligada")
    cabecalhos = {"Authorization": f"Bearer {settings.MP_TOKEN}", "Accept": "application/json"}
    if corpo is not None:
        cabecalhos["Content-Type"] = "application/json"
        cabecalhos["X-Idempotency-Key"] = str(uuid.uuid4())
    pedido = urllib.request.Request(  # noqa: S310 - endereço fixo, em HTTPS
        ENDERECO + caminho,
        data=None if corpo is None else json.dumps(corpo).encode(),
        headers=cabecalhos,
        method=metodo,
    )
    try:
        with _abrir(pedido, timeout=ESPERA) as resposta:
            dados = json.loads(resposta.read(TAMANHO_MAXIMO))
    except urllib.error.HTTPError as erro:
        erro.close()
        raise Recusado(erro.code) from None
    except (OSError, ValueError, http.client.HTTPException) as erro:
        raise Indisponivel(type(erro).__name__) from None
    if not isinstance(dados, dict):
        raise Indisponivel("resposta inesperada")
    return dados


def _numero(valor: str) -> str:
    if not NUMERO.fullmatch(valor):
        raise Recusado(404)
    return quote(valor, safe="")


def pagina_oficial(endereco: str) -> str:
    """Só leva o cliente a uma página do próprio Mercado Pago."""
    partes = urlsplit(endereco)
    casa = partes.hostname or ""
    if partes.scheme != "https" or not any(casa == c or casa.endswith(f".{c}") for c in CASAS):
        raise Indisponivel("página de pagamento inesperada")
    return endereco


def criar_mensal(
    *, referencia: str, email: str, centavos: int, volta: str, inicio: str | None
) -> tuple[str, str]:
    """Devolve o número da assinatura e a página onde a pessoa informa o cartão."""
    recorrencia: dict[str, Any] = {
        "frequency": 1,
        "frequency_type": "months",
        "transaction_amount": centavos / 100,
        "currency_id": "BRL",
    }
    if inicio:
        recorrencia["start_date"] = inicio
    dados = _pedir("POST", "/preapproval", {
        "reason": "Financeiro - plano mensal",
        "external_reference": referencia,
        "payer_email": email,
        "auto_recurring": recorrencia,
        "back_url": volta,
        "status": "pending",
    })  # fmt: skip
    if not NUMERO.fullmatch(str(dados.get("id", ""))):
        raise Indisponivel("assinatura sem número")
    return str(dados["id"]), pagina_oficial(str(dados.get("init_point", "")))


def criar_anual(*, referencia: str, centavos: int, volta: str, ate: str) -> str:
    """Pagamento único, por Pix ou cartão. Devolve a página de pagamento."""
    dados = _pedir("POST", "/checkout/preferences", {
        "items": [{
            "id": "anual", "title": "Financeiro - plano anual", "quantity": 1,
            "unit_price": centavos / 100, "currency_id": "BRL",
        }],
        "external_reference": referencia,
        "back_urls": {"success": volta, "pending": volta, "failure": volta},
        "auto_return": "approved",
        # Boleto leva dias para compensar e deixaria a pessoa sem acesso.
        "payment_methods": {
            "excluded_payment_types": [{"id": "ticket"}, {"id": "atm"}], "installments": 1,
        },
        "expires": True,
        "expiration_date_to": ate,
    })  # fmt: skip
    return pagina_oficial(str(dados.get("init_point", "")))


def ler_mensal(numero: str) -> dict[str, Any]:
    return _pedir("GET", f"/preapproval/{_numero(numero)}")


def ler_cobranca(numero: str) -> dict[str, Any]:
    return _pedir("GET", f"/authorized_payments/{_numero(numero)}")


def ler_pagamento(numero: str) -> dict[str, Any]:
    return _pedir("GET", f"/v1/payments/{_numero(numero)}")


def cobrancas_da_mensal(numero: str) -> list[dict[str, Any]]:
    """As 50 primeiras bastam para 4 anos. As seguintes ainda chegam pelos avisos."""
    filtro = urlencode({"preapproval_id": numero, "limit": 50})
    return list(_pedir("GET", f"/authorized_payments/search?{filtro}").get("results") or [])


def pagamentos_da_referencia(referencia: str) -> list[dict[str, Any]]:
    filtro = urlencode({
        "external_reference": referencia, "sort": "date_created", "criteria": "desc",
        "range": "date_created", "begin_date": "NOW-14MONTHS", "end_date": "NOW", "limit": 50,
    })  # fmt: skip
    return list(_pedir("GET", f"/v1/payments/search?{filtro}").get("results") or [])


def cancelar_mensal(numero: str) -> None:
    """Cancelar de novo não é erro: o resultado pedido já está valendo."""
    try:
        _pedir("PUT", f"/preapproval/{_numero(numero)}", {"status": "cancelled"})
    except Recusado as erro:
        if erro.codigo != 400 or ler_mensal(numero).get("status") != "cancelled":
            raise
