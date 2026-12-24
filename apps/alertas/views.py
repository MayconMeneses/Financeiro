from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_safe

from apps.alertas import servicos
from apps.alertas.consultas import Tipo, alertas, preferencias
from apps.alertas.forms import AlertasForm
from apps.nucleo.acoes import ip_de
from apps.planejamento.servicos import atualizar
from apps.recorrencias.servicos import gerar_pendentes


@require_safe
def lista(request):
    gerar_pendentes(request.user)
    todos = alertas(request.user, atualizar(request.user))
    contexto = {
        "urgentes": [a for a in todos if a.urgente],
        "outros": [a for a in todos if not a.urgente],
        "desligados": len(preferencias(request.user).desligados),
    }
    return render(request, "alertas/lista.html", contexto)


@require_http_methods(["GET", "HEAD", "POST"])
def configurar(request):
    atual = preferencias(request.user)
    inicial = {
        "antecedencia": atual.antecedencia,
        "percentual_orcamento": atual.percentual_orcamento,
        "percentual_renda": atual.percentual_renda,
    }
    inicial |= {tipo.value: tipo.value not in atual.desligados for tipo in Tipo}
    form = AlertasForm(request.POST or None, usuario=request.user, initial=inicial)
    if form.is_valid():
        campos = ("antecedencia", "percentual_orcamento", "percentual_renda")
        dados = {campo: form.cleaned_data[campo] for campo in campos}
        servicos.configurar(request.user, dados | {"desligados": form.desligados}, ip_de(request))
        messages.success(request, "Alertas gravados.")
        return redirect("alertas:lista")
    contexto = {
        "form": form,
        "titulo": "Configurar alertas",
        "explicacao": "Os alertas aparecem só dentro do sistema. Desmarque o que não quer ver.",
        "voltar": reverse("alertas:lista"),
    }
    return render(request, "nucleo/pagina_formulario.html", contexto)
