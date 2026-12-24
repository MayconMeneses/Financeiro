"""O sistema como aplicativo: manifesto, página de sistema fechado e o que fica guardado."""

from hashlib import sha256

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.template.loader import render_to_string
from django.templatetags.static import static
from django.urls import reverse
from django.views.decorators.http import require_safe

VISUAIS = (
    "estilo.css", "financas.css", "graficos.css", "importacao.css",
    "formularios.js", "aplicativo.js", "icone.svg",
)  # fmt: skip


@login_not_required
@require_safe
def manifesto(request):
    icones = [
        {"src": static(f"icone-{lado}.png"), "sizes": f"{lado}x{lado}", "type": "image/png"}
        for lado in (192, 512)
    ]
    dados = {
        "name": "Financeiro",
        "short_name": "Financeiro",
        "description": "Sistema privado de gestão financeira pessoal.",
        "lang": "pt-BR",
        "id": reverse("nucleo:inicio"),
        "start_url": reverse("nucleo:inicio"),
        "scope": reverse("nucleo:inicio"),
        "display": "standalone",
        "background_color": "#ffffff",
        "theme_color": "#12443f",
        "icons": [*icones, icones[1] | {"purpose": "maskable"}],
    }
    return JsonResponse(dados, content_type="application/manifest+json")


def _aviso() -> str:
    # Sem a requisição: esta página fica guardada no navegador e não pode ter dados da conta.
    return render_to_string("nucleo/sem_conexao.html", {"na_internet": settings.HTTPS})


@login_not_required
@require_safe
def sem_conexao(request):
    return HttpResponse(_aviso())


@login_not_required
@require_safe
def servico(request):
    arquivos = [static(nome) for nome in VISUAIS]
    versao = sha256("".join([_aviso(), *arquivos]).encode()).hexdigest()[:12]
    contexto = {"versao": versao, "aviso": reverse("nucleo:sem_conexao"), "arquivos": arquivos}
    return render(request, "nucleo/servico.js", contexto, content_type="text/javascript")
