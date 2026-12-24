"""Único ponto de gravação da auditoria."""

from typing import Any

from apps.auditoria.models import Evento
from apps.nucleo.isolamento import como_usuario
from apps.nucleo.middleware import requisicao_atual

PROIBIDOS = ("senha", "password", "codigo", "token", "chave", "conteudo", "sessao")


def _verificar(dados: dict[str, Any] | None) -> None:
    for campo in dados or {}:
        if any(p in campo.lower() for p in PROIBIDOS):
            raise ValueError(f"Campo sigiloso não pode ir para a auditoria: {campo}")


def registrar(
    operacao: str,
    *,
    usuario=None,
    objeto=None,
    antes: dict[str, Any] | None = None,
    depois: dict[str, Any] | None = None,
    ip: str | None = None,
) -> None:
    """Deve ser chamada na mesma transação da operação que descreve."""
    _verificar(antes)
    _verificar(depois)
    with como_usuario(usuario.pk if usuario else None):
        Evento.objects.create(
            usuario=usuario,
            operacao=operacao,
            objeto_tipo=objeto._meta.label_lower if objeto is not None else "",
            objeto_id=str(objeto.pk) if objeto is not None else "",
            antes=antes,
            depois=depois,
            endereco_ip=ip or None,
            requisicao="" if requisicao_atual.get() == "-" else requisicao_atual.get(),
        )
