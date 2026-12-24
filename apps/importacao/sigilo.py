"""Extratos às vezes trazem o número completo do cartão. Ele nunca é gravado."""

import re

_CANDIDATO = re.compile(r"\d(?:[ .\-]?\d){12,}")


def _valido(digitos: str) -> bool:
    """Verificação de Luhn, usada por todos os cartões."""
    soma = 0
    for n, d in enumerate(reversed(digitos)):
        dobro = int(d) * (1 + n % 2)
        soma += dobro - 9 if dobro > 9 else dobro
    return soma % 10 == 0


def _ocultar(achado: re.Match) -> str:
    """Procura o cartão em qualquer posição: a data ou os centavos podem vir grudados nele."""
    texto = achado[0]
    posicoes = [i for i, c in enumerate(texto) if c.isdigit()]
    digitos = "".join(texto[i] for i in posicoes)
    ocultos: set[int] = set()
    for tamanho in range(13, 20):
        for inicio in range(len(digitos) - tamanho + 1):
            if _valido(digitos[inicio : inicio + tamanho]):
                ocultos.update(range(inicio, inicio + tamanho))
    if not ocultos:
        return texto
    primeiro, ultimo = min(ocultos), max(ocultos)
    fim = digitos[ultimo - 3 : ultimo + 1]
    return f"{texto[: posicoes[primeiro]]}•••• {fim}{texto[posicoes[ultimo] + 1 :]}"


def ocultar_cartoes(texto: str) -> str:
    return _CANDIDATO.sub(_ocultar, texto)
