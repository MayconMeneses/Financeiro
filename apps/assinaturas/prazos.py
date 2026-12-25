"""Até quando a conta pode ser usada. Só o teste e pagamentos aprovados contam.

A situação da assinatura no Mercado Pago não serve de prova: ela aparece como autorizada mesmo
com a cobrança atrasada ou encerrada.
"""

import secrets
import string
from dataclasses import dataclass
from datetime import date

from django.conf import settings
from django.utils import timezone

from apps.assinaturas import planos
from apps.assinaturas.models import Assinatura, PagamentoAssinatura
from apps.dominio.datas import somar_meses
from apps.nucleo.tempo import hoje

TESTE, EM_DIA, ESPERA, ATRASO, ENCERRADA = "teste", "em_dia", "espera", "atraso", "encerrada"


@dataclass(frozen=True)
class Prazo:
    situacao: str
    # Último dia de uso com o que já foi pago ou com o teste.
    vence: date
    # Último dia de uso contando a tolerância.
    ate: date
    aviso: bool = False

    @property
    def liberado(self) -> bool:
        return self.situacao != ENCERRADA


def cobra(usuario) -> bool:
    """Quem administra o sistema não paga por ele."""
    return settings.COBRANCA_LIGADA and not usuario.administrador


def obter(usuario) -> Assinatura:
    """O teste começa no primeiro uso com a cobrança ligada, também para contas antigas."""
    # Só letras: o Mercado Pago recusa referências que pareçam telefone, documento ou cartão.
    sorteio = "".join(secrets.choice(string.ascii_lowercase) for _ in range(24))
    return Assinatura.objects.get_or_create(
        usuario=usuario,
        defaults={"referencia": f"{usuario.pk}-{sorteio}", "teste_ate": hoje() + planos.TESTE},
    )[0]


def anual_em_vigor(assinatura: Assinatura) -> bool:
    ultimo = _validos(assinatura).last()
    return bool(
        ultimo
        and ultimo.plano == planos.ANUAL
        and assinatura.pago_ate
        and assinatura.pago_ate >= hoje()
    )


def _validos(assinatura: Assinatura):
    return PagamentoAssinatura.objects.filter(
        usuario=assinatura.usuario_id, situacao__in=PagamentoAssinatura.VALIDAS
    ).order_by("aprovado_em", "id")


def recalcular(assinatura: Assinatura) -> None:
    """Refaz a conta inteira: aviso repetido, fora de ordem ou devolução dão o mesmo resultado.

    Quem paga antes do fim não perde os dias que faltavam.
    """
    ate = None
    for pagamento in _validos(assinatura):
        inicio = max(timezone.localdate(pagamento.aprovado_em), ate or assinatura.teste_ate)
        ate = somar_meses(inicio, planos.MESES[pagamento.plano])
    assinatura.pago_ate = ate
    assinatura.save(update_fields=["pago_ate"])


def prazo(assinatura: Assinatura) -> Prazo:
    dia = hoje()
    vence = max(assinatura.teste_ate, assinatura.pago_ate or assinatura.teste_ate)
    ate = vence
    if assinatura.pago_ate:
        ate = max(ate, assinatura.pago_ate + planos.TOLERANCIA)
    elif assinatura.autorizada_em and assinatura.mensal_em_curso:
        # Quem assina durante o teste só é cobrado no fim dele.
        cobranca = max(assinatura.autorizada_em, assinatura.teste_ate)
        ate = max(ate, cobranca + planos.PRIMEIRA_COBRANCA)
    if dia > ate:
        return Prazo(ENCERRADA, vence, ate)
    if dia > vence:
        return Prazo(ATRASO if assinatura.pago_ate else ESPERA, vence, ate, aviso=True)
    if assinatura.pago_ate:
        perto = dia >= vence - planos.AVISO_ANUAL
        return Prazo(EM_DIA, vence, ate, aviso=perto and anual_em_vigor(assinatura))
    perto = dia >= vence - planos.AVISO_TESTE
    return Prazo(TESTE, vence, ate, aviso=perto and not assinatura.mensal_em_curso)
