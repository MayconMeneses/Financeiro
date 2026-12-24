"""Pede a senha atual antes de uma operação sensível, com o mesmo limite do acesso."""

from django.contrib import messages
from django.utils import timezone

from apps.auditoria.servicos import registrar
from apps.contas.limites import TentativasEmExcesso, liberar, reservar
from apps.nucleo.acoes import ip_de


def aviso_de_espera(erro: TentativasEmExcesso) -> str:
    segundos = (erro.liberado_em - timezone.now()).total_seconds()
    minutos = max(1, int(-(-segundos // 60)))
    unidade = "minuto" if minutos == 1 else "minutos"
    return f"Muitas tentativas. Aguarde {minutos} {unidade} e tente de novo."


def confirmar_senha(request, form) -> int:
    """Valida um formulário que pede a senha atual, com o mesmo limite do acesso."""
    conta = f"confirmar:{request.user.pk}"
    try:
        reservar(conta, ip_de(request))
    except TentativasEmExcesso as erro:
        messages.error(request, aviso_de_espera(erro))
        return 429
    valido = form.is_valid()
    if "senha_atual" in form.errors:
        registrar("conta.confirmacao_falhou", usuario=request.user, ip=ip_de(request))
    else:
        # A senha atual está certa: errar a nova não conta como tentativa.
        liberar(conta, ip_de(request))
    return 200 if valido else 422
