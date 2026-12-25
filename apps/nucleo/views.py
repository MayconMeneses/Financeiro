import os

from django.contrib.auth.decorators import login_not_required
from django.db import connection
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.template.loader import render_to_string
from django.views.decorators.http import require_safe

from apps.alertas.consultas import Tipo, alertas
from apps.painel.tela import compor
from apps.planejamento.servicos import atualizar
from apps.recorrencias.servicos import gerar_pendentes


@require_safe
def inicio(request):
    gerar_pendentes(request.user)
    resumo = atualizar(request.user)
    ja_na_tela = {Tipo.SALDO, Tipo.CONTA_VENCIDA}
    avisos = [a for a in alertas(request.user, resumo) if a.tipo not in ja_na_tela]
    if resumo:
        resumo |= compor(request.user, resumo)
    resumo |= {"avisos": avisos[:5], "mais_avisos": max(0, len(avisos) - 5)}
    return render(request, "nucleo/inicio.html", resumo)


@login_not_required
@require_safe
def privacidade(request):
    return render(request, "nucleo/privacidade.html")


@login_not_required
@require_safe
def termos(request):
    return render(request, "nucleo/termos.html")


@login_not_required
@require_safe
def ajuda(request):
    return render(request, "nucleo/ajuda.html")


@login_not_required
@require_safe
def saude(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return JsonResponse({"estado": "ok"})


@login_not_required
@require_safe
def versao(request):
    return JsonResponse({"commit": os.environ.get("FIN_VERSAO", "")[:12] or "unknown"})


@login_not_required
@require_safe
def robots(request):
    return HttpResponse("User-agent: *\nDisallow: /\n", content_type="text/plain")


def _erro(request, status: int, titulo: str, texto: str):
    contexto = {"titulo": titulo, "texto": texto, "codigo": getattr(request, "identificador", "")}
    return render(request, "nucleo/erro.html", contexto, status=status)


@login_not_required
def falha_csrf(request, reason=""):
    return _erro(
        request,
        403,
        "O formulário expirou",
        "Nada foi gravado. Volte, atualize a página e envie de novo.",
    )


@login_not_required
def pagina_404(request, exception=None):
    return _erro(request, 404, "Página não encontrada", "O endereço não existe ou foi removido.")


@login_not_required
def pagina_500(request):
    # Sem contexto da requisição: se o banco caiu, consultar o usuário falharia de novo.
    contexto = {
        "titulo": "Algo deu errado",
        "texto": "A operação pode não ter sido concluída. Confira antes de repetir.",
        "codigo": getattr(request, "identificador", ""),
    }
    return HttpResponse(render_to_string("nucleo/erro.html", contexto), status=500)
