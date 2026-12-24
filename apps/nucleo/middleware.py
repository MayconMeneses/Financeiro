"""Identificação da requisição e cabeçalhos de segurança."""

import logging
import uuid
from contextvars import ContextVar

requisicao_atual: ContextVar[str] = ContextVar("requisicao_atual", default="-")

POLITICA_CSP = "; ".join(
    [
        "default-src 'none'",
        "script-src 'self'",
        "style-src 'self'",
        "img-src 'self' data:",
        "font-src 'self'",
        "connect-src 'self'",
        "manifest-src 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
        "base-uri 'none'",
    ]
)


class FiltroRequisicao(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.requisicao = requisicao_atual.get()
        return True


class IdentificadorDaRequisicao:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.identificador = uuid.uuid4().hex[:12]
        marca = requisicao_atual.set(request.identificador)
        try:
            resposta = self.get_response(request)
            resposta["X-Request-ID"] = request.identificador
            return resposta
        finally:
            requisicao_atual.reset(marca)


class CabecalhosDeSeguranca:
    """Vem depois do WhiteNoise: só afeta páginas, nunca arquivos estáticos."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        resposta = self.get_response(request)
        resposta["Content-Security-Policy"] = POLITICA_CSP
        resposta["Permissions-Policy"] = "camera=(), geolocation=(), microphone=(), payment=()"
        resposta["Cache-Control"] = "no-store, private"
        resposta["X-Robots-Tag"] = "noindex, nofollow"
        return resposta
