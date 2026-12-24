from config.ambiente import AMBIENTE

AVISOS = {
    "dev": "Ambiente de desenvolvimento. Use somente dados fictícios.",
    "demo": "Demonstração. Todos os dados são fictícios.",
    "teste": "Ambiente de teste. Todos os dados são fictícios.",
}


def ambiente(request) -> dict[str, str]:
    return {"aviso_ambiente": AVISOS.get(AMBIENTE, "")}
