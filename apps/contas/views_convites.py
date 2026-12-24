"""Quem administra vê quais contas existem e convida pessoas. Nunca vê os lançamentos delas."""

from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from apps.contas import convites
from apps.contas.forms import ConviteForm
from apps.contas.models import Usuario
from apps.nucleo.acoes import ip_de


def _exigir_administrador(request) -> None:
    if not request.user.administrador:
        raise Http404


@require_http_methods(["GET", "HEAD", "POST"])
def convidar(request):
    _exigir_administrador(request)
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
