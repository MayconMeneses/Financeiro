"""Conversa com o painel central, que cuida do plano e da cobrança de cada cliente."""

import http.client
import json
import re
import urllib.error
import urllib.request
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode

from django.conf import settings

from apps.assinaturas.mercadopago import Indisponivel, Recusado, SemDesvio, pagina_oficial
from apps.central.models import LigacaoCentral
from apps.comprovantes import cifra

ESPERA = 5
ESPERA_DO_PAGAMENTO = 20  # o painel central ainda consulta o Mercado Pago
TAMANHO_MAXIMO = 100_000
TEXTO = re.compile(r"[A-Za-z0-9_.-]{1,40}")
_abrir = urllib.request.build_opener(SemDesvio).open


def guardar_chave(chave: str, cliente: int) -> bytes:
    return cifra.cifrar(chave.encode(), cliente, "painel-central")


def _pedir(ligacao: LigacaoCentral, acao: str, corpo: dict | None = None, espera: int = ESPERA):
    if not settings.CENTRAL_LIGADA:
        raise Indisponivel("painel central desligado")
    chave = cifra.decifrar(bytes(ligacao.chave_cifrada), ligacao.cliente, "painel-central")
    pedido = urllib.request.Request(  # noqa: S310 - endereço da configuração, em HTTPS
        f"{settings.CENTRAL_URL}/api/trpc/{acao}",
        data=None if corpo is None else json.dumps(corpo).encode(),
        headers={
            "Authorization": f"Bearer {chave.decode()}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
    )
    try:
        with _abrir(pedido, timeout=espera) as resposta:
            dados = json.loads(resposta.read(TAMANHO_MAXIMO))
        return dados["result"]["data"]
    except urllib.error.HTTPError as erro:
        erro.close()
        raise Recusado(erro.code) from None
    except (OSError, ValueError, http.client.HTTPException, KeyError, TypeError) as erro:
        raise Indisponivel(type(erro).__name__) from None


def _inteiro(valor: Any) -> int:
    if type(valor) is not int or not 0 <= valor < 2**53:
        raise ValueError
    return valor


def _data(valor: Any) -> datetime:
    return datetime.fromtimestamp(_inteiro(valor) / 1000, UTC)


def _logico(valor: Any) -> bool:
    if type(valor) is not bool:
        raise ValueError
    return valor


def _curto(valor: Any) -> str:
    if not isinstance(valor, str) or not TEXTO.fullmatch(valor):
        raise ValueError
    return valor


def resumo(ligacao: LigacaoCentral) -> dict[str, Any]:
    """Confere campo a campo: uma resposta estranha não pode bloquear nem liberar ninguém."""
    # O teste grátis conta da ativação: o painel central só sabe dela por aqui, e a usa uma vez só.
    criada = int(ligacao.conta.criado_em.timestamp() * 1000) if ligacao.conta else 0
    entrada = urlencode({"input": json.dumps({"accessCreatedAt": criada})})
    dados = _pedir(ligacao, f"financeiro.billingSummary?{entrada}")
    try:
        limite = dados["graceEndsAt"]
        return {
            "situacao": _curto(dados["status"]),
            "bloqueada": _logico(dados["blocked"]),
            "centavos": _inteiro(dados["amountCents"]),
            "plano": _curto(dados["planKey"]),
            "vence_em": _data(dados["currentPeriodEnd"]),
            "tolerancia_ate": None if limite is None else _data(limite),
            "renova": _logico(dados["autoBilling"]),
        }
    except (KeyError, TypeError, ValueError, OverflowError, OSError) as erro:
        raise Indisponivel("resumo inesperado") from erro


def pagar(ligacao: LigacaoCentral, plano: str, email: str, volta: str) -> str:
    """Devolve a página do Mercado Pago, ou vazio quando não há nada a pagar."""
    corpo = {"planKey": plano, "payerEmail": email, "backUrl": volta}
    dados = _pedir(ligacao, "billing.changePlan", corpo, ESPERA_DO_PAGAMENTO)
    if isinstance(dados, dict) and dados.get("applied") is True:
        return ""
    return pagina_oficial(str(dados.get("checkoutUrl", "")) if isinstance(dados, dict) else "")


def cancelar(ligacao: LigacaoCentral) -> None:
    """A cobrança para na hora e o que já foi pago vale até o fim."""
    _pedir(ligacao, "billing.cancelSubscription", {}, ESPERA_DO_PAGAMENTO)


def encerrar(ligacao: LigacaoCentral) -> None:
    """Fim definitivo da cobrança. Sem a confirmação explícita, vale como não feito."""
    dados = _pedir(ligacao, "financeiro.closeAccount", {}, ESPERA_DO_PAGAMENTO)
    if not isinstance(dados, dict) or dados.get("closed") is not True:
        raise Indisponivel("encerramento não confirmado")
