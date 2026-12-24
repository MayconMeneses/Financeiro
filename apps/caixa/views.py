from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from apps.caixa import servicos
from apps.caixa.forms import ConfiguracaoForm
from apps.nucleo.acoes import ip_de
from apps.nucleo.tempo import hoje


@require_http_methods(["GET", "HEAD", "POST"])
def configurar(request):
    atual = servicos.configuracao(request.user)
    inicial = {
        "data_inicial": hoje(),
        "renda_referencia": 0,
        "meta_guardar": 5_000,
        "percentual_guardar": 50,
    }
    if atual:
        inicial = {campo: getattr(atual, campo) for campo in (*inicial, "saldo_inicial")}
    form = ConfiguracaoForm(request.POST or None, usuario=request.user, initial=inicial)
    if form.is_valid():
        servicos.configurar(request.user, form.cleaned_data, ip_de(request))
        messages.success(request, "Saldo e metas gravados.")
        return redirect("nucleo:inicio")
    return render(request, "caixa/configurar.html", {"form": form, "primeiro": atual is None})
