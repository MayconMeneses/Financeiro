"""Limpeza de texto digitado antes de ir para um arquivo."""

import re

_CONTROLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ufffe\uffff]")
_QUEBRAS = re.compile(r"[\t\r\n]+")
_FORMULA = ("=", "+", "-", "@", "＝", "＋", "－", "＠")


def limpar(texto: str) -> str:
    """Sem caracteres de controle nem quebras, que estragam a planilha."""
    return _QUEBRAS.sub(" ", _CONTROLE.sub("", texto)).strip()


def neutralizar(texto: str) -> str:
    """Impede que um texto seja executado como fórmula ao abrir o CSV."""
    texto = limpar(texto)
    return f"'{texto}" if texto.startswith(_FORMULA) else texto
