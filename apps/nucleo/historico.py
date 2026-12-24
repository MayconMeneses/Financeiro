"""Retrato dos campos para a auditoria."""

from datetime import date
from typing import Any

from django.db.models import Model


def _simples(valor: Any) -> Any:
    if isinstance(valor, date):
        return valor.isoformat()
    if isinstance(valor, Model):
        return valor.pk
    return valor


def retrato(objeto: Model, campos: tuple[str, ...]) -> dict[str, Any]:
    return {campo: _simples(getattr(objeto, campo)) for campo in campos}


def mudancas(antes: dict, depois: dict) -> dict[str, dict]:
    """Só os campos que mudaram. Vazio quando nada mudou."""
    alterados = [c for c in antes if antes[c] != depois[c]]
    if not alterados:
        return {}
    return {"antes": {c: antes[c] for c in alterados}, "depois": {c: depois[c] for c in alterados}}
