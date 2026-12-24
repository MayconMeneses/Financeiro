"""Pedido do link por e-mail e criação da nova senha. Sem envio configurado, não existem."""

from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_not_required
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from apps.contas import link_senha
from apps.contas.confirmacao import aviso_de_espera
from apps.contas.forms import NovaSenhaForm, PedirLinkForm
from apps.contas.limites import TentativasEmExcesso

FORMULARIO = require_http_methods(["GET", "HEAD", "POST"])


def _com_email(view):
    @wraps(view)
    def conferida(request, *args, **kwargs):
        if not settings.EMAIL_LIGADO:
            raise Http404
        return view(request, *args, **kwargs)

    return conferida


@login_not_required
@FORMULARIO
@_com_email
def pedir(request):
    form = PedirLinkForm(request.POST or None)
    status = 200
    if form.is_valid():
        email, ip = form.cleaned_data["email"], request.META.get("REMOTE_ADDR", "")
        try:
            link_senha.pedir(email, ip, request.build_absolute_uri)
        except TentativasEmExcesso as erro:
            form.add_error(None, aviso_de_espera(erro))
            status = 429
        else:
            return render(request, "contas/link_enviado.html")
    return render(request, "contas/pedir_link.html", {"form": form}, status=status)


@login_not_required
@FORMULARIO
@_com_email
def nova_senha(request, pk: int, token: str):
    try:
        usuario = link_senha.dono_do_link(pk, token)
        form = NovaSenhaForm(request.POST or None, usuario=usuario)
        if form.is_valid():
            ip = request.META.get("REMOTE_ADDR", "")
            link_senha.trocar(pk, token, form.cleaned_data["senha"], ip)
            logout(request)  # o acesso deste navegador, se havia, acabou de ser encerrado
            messages.success(request, "Senha alterada. Entre com a nova senha.")
            return redirect("contas:entrar")
    except link_senha.LinkInvalido:
        return render(request, "contas/link_vencido.html", status=404)
    return render(request, "contas/nova_senha.html", {"form": form})
