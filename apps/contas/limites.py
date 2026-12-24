"""Espera crescente após tentativas repetidas, por conta e por endereço."""

from datetime import datetime, timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from apps.contas.models import LimiteTentativa

LIVRES_POR_CONTA = 5
LIVRES_POR_ENDERECO = 20
ESPERA_MAXIMA = timedelta(hours=1)
ESQUECER_APOS = timedelta(hours=24)


class TentativasEmExcesso(Exception):
    def __init__(self, liberado_em: datetime):
        self.liberado_em = liberado_em
        super().__init__("Tentativas em excesso")


def _chave(tipo: str, valor: str) -> str:
    return salted_hmac(f"limite.{tipo}", valor, algorithm="sha256").hexdigest()


def espera(falhas: int, livres: int) -> timedelta:
    if falhas < livres:
        return timedelta(0)
    return min(timedelta(minutes=2 ** min(falhas - livres, 10)), ESPERA_MAXIMA)


def _chaves(conta: str, ip: str) -> list[tuple[str, int]]:
    pares = [(_chave("conta", conta), LIVRES_POR_CONTA), (_chave("ip", ip), LIVRES_POR_ENDERECO)]
    return sorted(pares)  # ordem fixa evita impasse entre duas requisições


@transaction.atomic
def reservar(conta: str, ip: str) -> bool:
    """Conta a tentativa antes de verificar a senha, para que pedidos simultâneos não escapem.

    Devolve se esta tentativa iniciou uma espera, caso ela falhe.
    """
    agora = timezone.now()
    registros = []
    for chave, livres in _chaves(conta, ip):
        LimiteTentativa.objects.bulk_create(
            [LimiteTentativa(chave=chave, ultima_falha=agora)], ignore_conflicts=True
        )
        registro = LimiteTentativa.objects.select_for_update().get(chave=chave)
        if registro.bloqueado_ate and registro.bloqueado_ate > agora:
            raise TentativasEmExcesso(registro.bloqueado_ate)
        registros.append((registro, livres))
    for registro, livres in registros:
        if agora - registro.ultima_falha > ESQUECER_APOS:
            registro.falhas = 0
        registro.falhas += 1
        registro.ultima_falha = agora
        pausa = espera(registro.falhas, livres)
        registro.bloqueado_ate = agora + pausa if pausa else None
        registro.save()
    return any(registro.bloqueado_ate for registro, _ in registros)


@transaction.atomic
def liberar(conta: str, ip: str) -> None:
    """Após um acesso correto, zera a conta e devolve a tentativa reservada do endereço."""
    # Zera em vez de apagar: outro pedido pode estar esperando por este registro.
    LimiteTentativa.objects.filter(chave=_chave("conta", conta)).update(
        falhas=0, bloqueado_ate=None
    )
    registro = LimiteTentativa.objects.select_for_update().filter(chave=_chave("ip", ip)).first()
    if registro:
        registro.falhas = max(0, registro.falhas - 1)
        registro.bloqueado_ate = None
        registro.save()


def esquecer(*contas: str) -> None:
    """Remove os contadores de uma conta excluída."""
    LimiteTentativa.objects.filter(chave__in=[_chave("conta", c) for c in contas]).delete()
