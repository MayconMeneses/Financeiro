"""Uma linha no tempo, com o zero marcado. Ponto negativo fica em vermelho."""

from datetime import date

from apps.graficos.base import DIREITA, ESQUERDA, Escala, Grafico, reais

MARCAS_ATE = 13
VAO_DOS_VALORES = 54  # os valores do eixo ficam à esquerda, sem a linha por cima


def linha(
    titulo: str, rotulos: list[str], valores: list[int], nome: str,
    datas: list[date] | None = None, **extra,
) -> Grafico:  # fmt: skip
    """Com datas, a distância entre os pontos acompanha o tempo de verdade."""
    escala = Escala.para(valores)
    quantos = len(valores)
    inicio, fim = ESQUERDA + VAO_DOS_VALORES, DIREITA - 8
    total = (datas[-1] - datas[0]).days if datas else quantos - 1
    pontos = []
    for i, valor in enumerate(valores):
        x = (inicio + fim) // 2
        if total:
            passo = (datas[i] - datas[0]).days if datas else i
            x = inicio + (fim - inicio) * passo // total
        pontos.append(
            {
                "x": x, "y": escala.y(valor), "negativo": valor < 0,
                "marca": quantos <= MARCAS_ATE or valor < 0 or i == quantos - 1,
                "rotulo": _rotulo(rotulos, i), "ancora": _ancora(i, quantos),
                "dica": f"{rotulos[i]}. {nome}: {reais(valor)}",
            }
        )  # fmt: skip
    dados = {
        "pontos": pontos,
        "caminho": " ".join(f"{p['x']},{p['y']}" for p in pontos),
        "guias": escala.guias,
    }
    return Grafico(
        "linha", titulo, dados, cabecalho=["Quando", nome],
        linhas=[[r, reais(v)] for r, v in zip(rotulos, valores, strict=True)],
        legenda=[("estouro", "Abaixo de zero")] if any(v < 0 for v in valores) else [],
        **extra,
    )  # fmt: skip


def _rotulo(rotulos: list[str], i: int) -> str:
    quantos = len(rotulos)
    if quantos <= 6 and rotulos[i][:1].isalpha():
        return rotulos[i].split("/")[0]
    return rotulos[i] if i in (0, quantos - 1) else ""


def _ancora(i: int, quantos: int) -> str:
    if quantos > 1 and i == 0:
        return "inicio"
    return "fim" if quantos > 1 and i == quantos - 1 else "meio"
