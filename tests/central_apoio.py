"""Painel central de mentira: responde como o verdadeiro, sem sair do computador."""

import json
import secrets
import time
import urllib.error
from email.message import Message
from io import BytesIO
from urllib.parse import parse_qs

import pytest
from django.test import Client
from django.utils import timezone

from apps.central import painel, recebimento

DIA = 86_400_000


class PainelFalso:
    def __init__(self) -> None:
        self.pagina = "https://www.mercadopago.com.br/subscriptions/checkout?id=1"
        self.resumos: dict[str, dict] = {}
        self.pedidos: list[tuple[str, str, dict | None]] = []
        self.recusar = 0
        self.ativada = 0
        self.fechado: object = {"closed": True}

    def abrir(self, pedido, timeout):
        chave = pedido.get_header("Authorization").removeprefix("Bearer ")
        acao, _, entrada = pedido.full_url.rsplit("/", 1)[1].partition("?")
        if entrada:
            self.ativada = json.loads(parse_qs(entrada)["input"][0])["accessCreatedAt"]
        self.pedidos.append((acao, chave, json.loads(pedido.data) if pedido.data else None))
        if self.recusar:
            raise urllib.error.HTTPError(
                pedido.full_url, self.recusar, "", Message(), BytesIO(b"{}")
            )
        dados = {
            "financeiro.billingSummary": lambda: self.resumos[chave],
            "billing.changePlan": lambda: {"checkoutUrl": self.pagina},
            "billing.cancelSubscription": lambda: {"effectiveAt": 1},
            "financeiro.closeAccount": lambda: self.fechado,
        }[acao]()
        return BytesIO(json.dumps({"result": {"data": dados}}).encode())


def resumo(**mudancas) -> dict:
    agora = int(timezone.now().timestamp() * 1000)
    return {
        "status": "trial", "blocked": False, "amountCents": 2499, "planKey": "financeiro",
        "planName": "Financeiro", "currentPeriodEnd": agora + 7 * DIA, "pastDueSince": None,
        "graceEndsAt": None, "autoBilling": False,
    } | mudancas  # fmt: skip


def nova_chave() -> str:
    return "rk_live_" + secrets.token_hex(32)


def pedir(caminho, dados, numero="", momento=None, assinatura=None):
    corpo = json.dumps(dados).encode()
    numero = numero or secrets.token_hex(16)
    momento = str(int(time.time()) if momento is None else momento)
    return Client().post(
        caminho,
        corpo,
        content_type="application/json",
        headers={
            "X-Central-Timestamp": momento,
            "X-Central-Nonce": numero,
            "X-Central-Signature": assinatura or recebimento.assinar(momento, numero, corpo),
        },
    )


def pedir_cadastro(cliente=42, chave="", numero="", momento=None, assinatura=None, **mudancas):
    dados = {
        "action": "create-account", "clientId": cliente, "name": "Caio",
        "email": "caio@exemplo.test", "apiKey": chave or nova_chave(), "operator": "operador.1",
    } | mudancas  # fmt: skip
    return pedir("/central/contas/", dados, numero, momento, assinatura)


@pytest.fixture
def central(settings, monkeypatch):
    settings.CENTRAL_LIGADA = True
    settings.CENTRAL_URL = "https://central.exemplo.test"
    settings.CENTRAL_SEGREDO = "segredo-ficticio-de-teste-com-mais-de-32"
    falso = PainelFalso()
    monkeypatch.setattr(painel, "_abrir", falso.abrir)
    return falso
