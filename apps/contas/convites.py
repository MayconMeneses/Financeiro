"""Convites: só quem administra o sistema abre espaço para uma conta nova."""

import base64
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from apps.auditoria.servicos import registrar
from apps.contas.models import Convite

VALIDADE = timedelta(days=7)


def _resumo(codigo: str) -> str:
    limpo = codigo.upper().replace("-", "").replace(" ", "")
    return salted_hmac("convite", limpo, algorithm="sha256").hexdigest()


def pendentes():
    if settings.CENTRAL_LIGADA:  # as contas nascem no painel central, que cuida do plano delas
        return Convite.objects.none()
    return Convite.objects.filter(usado_em=None, expira_em__gt=timezone.now())


def valido(codigo: str) -> bool:
    return pendentes().filter(codigo_hash=_resumo(codigo)).exists()


@transaction.atomic
def criar(administrador, para: str, ip: str) -> str:
    """O código só existe nesta resposta. No banco fica apenas o resumo."""
    bruto = base64.b32encode(secrets.token_bytes(10)).decode()  # 80 bits
    codigo = "-".join(bruto[i : i + 4] for i in range(0, 16, 4))
    convite = Convite.objects.create(
        codigo_hash=_resumo(codigo), para=para, expira_em=timezone.now() + VALIDADE
    )
    registrar("convite.criado", usuario=administrador, objeto=convite, ip=ip)
    return codigo


@transaction.atomic
def cancelar(administrador, convite: Convite, ip: str) -> None:
    registrar("convite.cancelado", usuario=administrador, objeto=convite, ip=ip)
    convite.delete()


def usar(codigo: str) -> bool:
    """Um convite vale para uma conta. Chamar dentro da transação que cria a conta."""
    agora = timezone.now()
    return bool(pendentes().filter(codigo_hash=_resumo(codigo)).update(usado_em=agora))
