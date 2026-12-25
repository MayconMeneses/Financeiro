"""Leitura da configuração por ambiente. Os segredos ficam fora do repositório."""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

AMBIENTES = ("real", "dev", "demo", "teste")
AMBIENTE = os.environ.get("FIN_AMBIENTE", "dev")
PASTA_DADOS = Path(os.environ.get("FIN_DADOS", r"C:\FinanceiroDados"))

if AMBIENTE not in AMBIENTES:
    raise ImproperlyConfigured(f"FIN_AMBIENTE deve ser um de: {', '.join(AMBIENTES)}")


def _ler_arquivo(nome: str) -> dict[str, str]:
    caminho = PASTA_DADOS / "segredos" / nome
    if not caminho.exists():
        return {}
    linhas = caminho.read_text(encoding="utf-8").splitlines()
    return dict(linha.split("=", 1) for linha in linhas if "=" in linha)


_valores = _ler_arquivo(f"{AMBIENTE}.env")
if os.environ.get("FIN_DONO") == "1":
    _valores |= _ler_arquivo(f"{AMBIENTE}.dono.env")
_valores |= {k: v for k, v in os.environ.items() if k.startswith("FIN_")}


def ler(nome: str, padrao: str | None = None) -> str:
    valor = _valores.get(nome, padrao)
    if valor is None:
        raise ImproperlyConfigured(
            f"Configuração ausente: {nome}. Execute: python scripts/banco.py preparar"
        )
    return valor


def ligado(nome: str) -> bool:
    return ler(nome, "0") == "1"


def lista(nome: str, padrao: str = "") -> list[str]:
    return [v.strip() for v in ler(nome, padrao).split(",") if v.strip()]


def conferir_central(endereco: str, segredo: str, *, cobranca: bool) -> bool:
    """Meia configuração, ou dois sistemas cobrando a mesma pessoa, impede o sistema de abrir."""
    if not endereco and not segredo:
        return False
    if not endereco.startswith("https://") or len(segredo) < 32:
        raise ImproperlyConfigured("FIN_CENTRAL_URL em https e FIN_CENTRAL_SEGREDO com 32+ letras.")
    if cobranca:
        raise ImproperlyConfigured("Use a cobrança direta ou o painel central, nunca os dois.")
    return True
