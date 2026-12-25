from django.conf import settings

from config.ambiente import AMBIENTE

AVISOS = {
    "dev": "Ambiente de desenvolvimento. Use somente dados fictícios.",
    "demo": "Demonstração. Todos os dados são fictícios.",
    "teste": "Ambiente de teste. Todos os dados são fictícios.",
}


def ambiente(request) -> dict[str, object]:
    return {
        "aviso_ambiente": AVISOS.get(AMBIENTE, ""),
        "na_internet": settings.HTTPS,
        "email_ligado": settings.EMAIL_LIGADO,
        "cobranca_ligada": settings.COBRANCA_LIGADA,
        "central_ligada": settings.CENTRAL_LIGADA,
        "plano_central": getattr(request, "plano_central", None),
        "prazo_de_uso": getattr(request, "prazo", None),
    }
