"""Colunas lado a lado, por mês. O que passa do limite fica em vermelho."""

from dataclasses import dataclass
from typing import Any

from apps.graficos.base import DIREITA, Escala, Grafico, reais

MAXIMO_DE_GRUPOS = 24
LARGURA_MAXIMA = 20
INICIO = 64  # à esquerda ficam os valores do eixo, que as colunas não podem cobrir


@dataclass(frozen=True)
class Serie:
    nome: str
    valores: list[int]
    classe: str = "serie-1"
    limites: list[int] | None = None  # acima disso, vermelho
    nome_do_excesso: str = ""


def colunas(titulo: str, rotulos: list[str], series: list[Serie], **extra) -> Grafico:
    corte = max(0, len(rotulos) - MAXIMO_DE_GRUPOS)
    escala = Escala.para([v for s in series for v in s.valores[corte:]])
    quantos = len(rotulos) - corte
    passo = (DIREITA - INICIO) // max(1, quantos)
    largura = max(1, min(LARGURA_MAXIMA, (passo - 4) // len(series) - 2))
    grupos = []
    for n in range(quantos):
        i = n + corte
        centro = INICIO + passo * n + passo // 2
        x = centro - (len(series) * (largura + 2) - 2) // 2
        partes, textos = [], []
        for serie in series:
            valor = max(0, serie.valores[i])
            limite = serie.limites[i] if serie.limites else valor
            partes += _partes(escala, x, largura, valor, min(valor, max(0, limite)), serie.classe)
            textos.append(f"{serie.nome}: {reais(serie.valores[i])}")
            x += largura + 2
        mostrar = quantos <= 6 or n % (quantos // 6 + 1) == 0
        grupos.append(
            {
                "x": INICIO + passo * n, "largura": passo, "centro": centro, "partes": partes,
                "rotulo": rotulos[i].split("/")[0] if mostrar else "",
                "dica": f"{rotulos[i]}. " + ". ".join(textos),
            }
        )  # fmt: skip
    legenda = [(s.classe, s.nome) for s in series] if len(series) > 1 else []
    legenda += [
        ("estouro", s.nome_do_excesso)
        for s in series
        if s.limites
        and any(v > t for v, t in zip(s.valores[corte:], s.limites[corte:], strict=True))
    ]
    return Grafico(
        "colunas", titulo, {"grupos": grupos, "guias": escala.guias, "zero": escala.y(0)},
        cabecalho=["Mês", *(s.nome for s in series)],
        linhas=[[r, *(reais(s.valores[i]) for s in series)] for i, r in enumerate(rotulos)],
        legenda=legenda,
        nota=f"O desenho mostra os últimos {MAXIMO_DE_GRUPOS} meses." if corte else "",
        **extra,
    )  # fmt: skip


def _partes(
    escala: Escala, x: int, largura: int, valor: int, ate: int, classe: str
) -> list[dict[str, Any]]:
    zero, topo, dentro = escala.y(0), escala.y(valor), escala.y(ate)
    partes: list[dict[str, Any]] = [
        {"x": x, "y": dentro, "largura": largura, "altura": zero - dentro, "classe": classe}
    ]
    if valor > ate:
        altura = max(2, dentro - topo)  # excesso pequeno também aparece
        partes.append(
            {"x": x, "y": dentro - altura, "largura": largura, "altura": altura,
             "classe": "estouro"}
        )  # fmt: skip
    return [p for p in partes if p["y"] < zero]
