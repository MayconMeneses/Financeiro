"""Descrição curta do aparelho, para você reconhecer cada acesso."""

NAVEGADORES = (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"),
               ("Chrome/", "Chrome"), ("Safari/", "Safari"))  # fmt: skip
SISTEMAS = (("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"),
            ("Windows", "Windows"), ("Mac OS", "macOS"), ("Linux", "Linux"))  # fmt: skip


def descrever(agente: str) -> str:
    navegador = next((nome for marca, nome in NAVEGADORES if marca in agente), "Navegador")
    sistema = next((nome for marca, nome in SISTEMAS if marca in agente), "")
    return f"{navegador} no {sistema}" if sistema else navegador
