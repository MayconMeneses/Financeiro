"""Quem administra vê quais contas existem, convida e bloqueia. Nunca vê os lançamentos delas."""

from django.conf import settings
from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from apps.assinaturas.mercadopago import Indisponivel
from apps.assinaturas.servicos import encerrar_cobranca
from apps.caixa.servicos import OperacaoInvalida
from apps.central.servicos import ligacao_de
from apps.contas import convites, servicos
from apps.contas.forms import ConviteForm
from apps.contas.models import Usuario
from apps.nucleo.acoes import ip_de


def _exigir_administrador(request) -> None:
    if not request.user.administrador:
        raise Http404


@require_http_methods(["GET", "HEAD", "POST"])
def convidar(request):
    _exigir_administrador(request)
    if request.method == "POST" and settings.CENTRAL_LIGADA:
        raise Http404
    form = ConviteForm(request.POST or None)
    codigo = ""
    if form.is_valid():
        codigo = convites.criar(request.user, form.cleaned_data["para"], ip_de(request))
        form = ConviteForm()
    contexto = {
        "form": form,
        "codigo": codigo,
        "endereco": request.build_absolute_uri(reverse("contas:cadastrar")),
        "convites": convites.pendentes(),
        "contas": Usuario.objects.order_by("pk"),
    }
    status = 422 if form.is_bound and form.errors else 200
    return render(request, "contas/convites.html", contexto, status=status)


@require_POST
def cancelar(request, pk: int):
    _exigir_administrador(request)
    convite = get_object_or_404(convites.pendentes(), pk=pk)
    convites.cancelar(request.user, convite, ip_de(request))
    messages.success(request, "Convite cancelado.")
    return redirect("contas:convites")


@require_POST
def bloqueio(request, pk: int, acao: str):
    _exigir_administrador(request)
    alvo = get_object_or_404(Usuario, pk=pk, administrador=False)
    bloquear = acao == "bloquear"
    if bloquear and ligacao_de(alvo):
        messages.error(request, "Esta conta é cuidada pelo painel central. Suspenda por lá, "
                       "para a cobrança também parar.")  # fmt: skip
        return redirect("contas:convites")
    servicos.mudar_bloqueio(request.user, alvo, bloquear, ip_de(request))
    if bloquear:
        try:
            encerrar_cobranca(alvo)
        except Indisponivel, OperacaoInvalida:
            messages.error(request, "A assinatura no Mercado Pago ainda não foi cancelada. "
                           "O sistema tenta de novo sozinho a cada hora.")  # fmt: skip
    feito = "bloqueada. Nada foi apagado" if bloquear else "reativada"
    messages.success(request, f"Conta de {alvo.nome} {feito}.")
    return redirect("contas:convites")
