from django.contrib import messages
from django.contrib.auth import logout
from django.http import StreamingHttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.http import content_disposition_header
from django.views.decorators.http import require_POST, require_safe

from apps.assinaturas.mercadopago import Indisponivel
from apps.assinaturas.servicos import encerrar_cobranca
from apps.auditoria.servicos import registrar
from apps.caixa.servicos import OperacaoInvalida
from apps.central import servicos as central
from apps.contas.confirmacao import confirmar_senha
from apps.contas.forms import SenhaAtualForm
from apps.contas.models import Usuario
from apps.copias import executar
from apps.nucleo.acoes import ip_de
from apps.privacidade import exportar, servicos
from apps.privacidade.forms import ExcluirContaForm

COBRANCA_ATIVA = (
    "Não foi possível cancelar a sua assinatura, então a conta não foi excluída. "
    "Tente de novo em alguns minutos."
)


def _ha_outras_contas(request) -> bool:
    return Usuario.objects.exclude(pk=request.user.pk).exists()


def _pode_excluir(request) -> bool:
    """Sem quem administra, ninguém cuidaria das cópias nem dos convites das outras contas."""
    return not (request.user.administrador and _ha_outras_contas(request))


def _form_excluir(request, dados=None):
    if not _pode_excluir(request):
        return None
    return ExcluirContaForm(
        dados,
        usuario=request.user,
        prefix="excluir",
        pode_apagar_copias=not _ha_outras_contas(request),
    )


def _pagina(request, *, form_exportar=None, form_excluir=None, status=200):
    contexto = {
        "form_exportar": form_exportar or SenhaAtualForm(usuario=request.user, prefix="exportar"),
        "form_excluir": form_excluir or _form_excluir(request),
        "outras_contas": _ha_outras_contas(request),
    }
    return render(request, "privacidade/dados.html", contexto, status=status)


@require_safe
def dados(request):
    return _pagina(request)


@require_POST
def baixar(request):
    form = SenhaAtualForm(request.POST, usuario=request.user, prefix="exportar")
    status = confirmar_senha(request, form)
    if status != 200:
        return _pagina(request, form_exportar=form if status == 422 else None, status=status)
    registrar("dados.exportados", usuario=request.user, objeto=request.user, ip=ip_de(request))
    resposta = StreamingHttpResponse(exportar.gerar(request.user), content_type="application/zip")
    nome = f"financeiro-meus-dados-{timezone.localdate():%Y-%m-%d}.zip"
    resposta["Content-Disposition"] = content_disposition_header(True, nome)
    return resposta


@require_POST
def excluir(request):
    form = _form_excluir(request, request.POST)
    if form is None:
        return _pagina(request, status=409)
    status = confirmar_senha(request, form)
    if status != 200:
        return _pagina(request, form_excluir=form if status == 422 else None, status=status)
    try:
        # Antes de tudo: sem a conta, ninguém mais conseguiria parar a cobrança.
        encerrar_cobranca(request.user)
        central.encerrar_cobranca(request.user)
    except Indisponivel, OperacaoInvalida:
        messages.error(request, COBRANCA_ATIVA)
        return _pagina(request, status=503)
    servicos.excluir_conta(request.user)
    logout(request)
    messages.success(request, "Conta excluída. Os dados foram apagados do sistema.")
    if form.cleaned_data.get("apagar_copias"):
        feito, motivo = executar.rodar("apagar-tudo")
        if feito:
            messages.success(request, "As cópias de segurança deste computador foram apagadas.")
        else:
            messages.error(request, f"Nem todas as cópias foram apagadas. {motivo}")
    return redirect("contas:entrar")
