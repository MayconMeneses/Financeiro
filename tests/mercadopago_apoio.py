"""Um Mercado Pago de mentira, na porta de saída HTTP. Nenhum teste chega à internet."""

import hashlib
import hmac
import io
import json
import urllib.error
from datetime import datetime
from urllib.parse import parse_qs, urlsplit

import pytest
from django.test import Client
from django.utils import timezone

from apps.assinaturas import mercadopago

SEGREDO = "segredo-de-teste"  # noqa: S105
AVISO = "/assinatura/aviso/"


class Falso:
    """Guarda assinaturas, cobranças e pagamentos e responde como a API."""

    def __init__(self):
        self.mensais, self.cobrancas, self.pagamentos = {}, {}, {}
        self.preferencias, self.pedidos = [], []
        self.fora_do_ar = False
        self.pagina = "https://www.mercadopago.com.br/subscriptions/checkout"

    def abrir(self, pedido, timeout):
        assert timeout <= 10
        assert pedido.get_header("Authorization") == "Bearer chave-de-teste"
        partes = urlsplit(pedido.full_url)
        assert (partes.scheme, partes.netloc) == ("https", "api.mercadopago.com")
        corpo = json.loads(pedido.data) if pedido.data else None
        self.pedidos.append((pedido.method, partes.path, corpo))
        if self.fora_do_ar:
            raise urllib.error.URLError("sem rede")
        resposta = self.responder(pedido.method, partes.path, corpo, parse_qs(partes.query))
        if resposta is None:
            raise urllib.error.HTTPError(pedido.full_url, 404, "", {}, io.BytesIO(b"{}"))
        return io.BytesIO(json.dumps(resposta).encode())

    def responder(self, metodo, caminho, corpo, busca):
        *_, pai, numero = caminho.split("/")
        if (metodo, caminho) == ("POST", "/preapproval"):
            novo = f"mensal{len(self.mensais) + 1}"
            self.mensais[novo] = {**corpo, "id": novo, "init_point": f"{self.pagina}?id={novo}"}
            return self.mensais[novo]
        if (metodo, caminho) == ("POST", "/checkout/preferences"):
            self.preferencias.append(corpo)
            return {"id": "p1", "init_point": self.pagina}
        if metodo == "PUT":
            if self.mensais[numero]["status"] == "cancelled":
                raise urllib.error.HTTPError(caminho, 400, "", {}, io.BytesIO(b"{}"))
            self.mensais[numero] |= corpo
            return self.mensais[numero]
        if caminho == "/authorized_payments/search":
            dela = busca["preapproval_id"][0]
            return {"results": [c for c in self.cobrancas.values() if c["preapproval_id"] == dela]}
        if caminho == "/v1/payments/search":
            ref = busca["external_reference"][0]
            achados = [p for p in self.pagamentos.values() if p["external_reference"] == ref]
            return {"results": achados}
        onde = {"preapproval": self.mensais, "authorized_payments": self.cobrancas}
        return onde.get(pai, self.pagamentos).get(numero)

    def pagar(self, numero, referencia, valor, quando: datetime | None = None, **mais):
        self.pagamentos[numero] = {
            "id": int(numero), "status": "approved", "external_reference": referencia,
            "currency_id": "BRL", "transaction_amount": valor,
            "date_approved": (quando or timezone.now()).isoformat(), **mais,
        }  # fmt: skip

    def cobrar(self, mensal, numero, **mais):
        """O Mercado Pago cobra uma parcela da assinatura mensal."""
        self.pagar(numero, self.mensais[mensal]["external_reference"], 24.99, **mais)
        situacao = self.pagamentos[numero]["status"]
        self.cobrancas[f"9{numero}"] = {
            "id": int(f"9{numero}"), "preapproval_id": mensal,
            "payment": {"id": int(numero), "status": situacao},
        }  # fmt: skip

    def chamadas(self, metodo):
        return [p for p in self.pedidos if p[0] == metodo]


@pytest.fixture
def mp(settings, monkeypatch):
    settings.MP_TOKEN, settings.MP_SEGREDO = "chave-de-teste", SEGREDO
    settings.COBRANCA_LIGADA = True
    falso = Falso()
    monkeypatch.setattr(mercadopago, "_abrir", falso.abrir)
    return falso


def avisar(tipo: str, numero: str, *, segredo=SEGREDO, assinado: str | None = None):
    texto = f"id:{(assinado or numero).lower()};request-id:req-1;ts:1704908010;"
    v1 = hmac.new(segredo.encode(), texto.encode(), hashlib.sha256).hexdigest()
    return Client(enforce_csrf_checks=True).post(
        f"{AVISO}?data.id={numero}&type={tipo}",
        data="{}", content_type="application/json",
        headers={"x-signature": f"ts=1704908010,v1={v1}", "x-request-id": "req-1"},
    )  # fmt: skip
