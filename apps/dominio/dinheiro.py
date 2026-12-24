"""Dinheiro em centavos inteiros. Nenhum valor passa por ponto flutuante."""

import re

MAXIMO = 9_999_999_999  # R$ 99.999.999,99
_COM_VIRGULA = re.compile(r"^([0-9]+|[0-9]{1,3}(?:\.[0-9]{3})+)(?:,([0-9]{1,2}))?$")
_COM_PONTO = re.compile(r"^([0-9]+)\.([0-9]{1,2})$")


def ler_reais(texto: str) -> int:
    """Converte '1.234,56', '1234,5', '12.50' ou 'R$ 10' em centavos."""
    limpo = re.sub(r"\s|R\$", "", texto)
    achado = _COM_PONTO.match(limpo) or _COM_VIRGULA.match(limpo)
    if not achado:
        raise ValueError("Digite um valor como 1.234,56.")
    centavos = int(achado[1].replace(".", "")) * 100 + int((achado[2] or "0").ljust(2, "0"))
    if centavos > MAXIMO:
        raise ValueError("O valor é maior que o permitido.")
    return centavos


def escrever_numero(centavos: int) -> str:
    reais, resto = divmod(abs(centavos), 100)
    sinal = "-" if centavos < 0 else ""
    return f"{sinal}{reais:,}".replace(",", ".") + f",{resto:02d}"


def escrever_reais(centavos: int) -> str:
    sinal = "-" if centavos < 0 else ""
    return f"{sinal}R$ {escrever_numero(abs(centavos))}"
