"""Peças comuns dos gráficos. Só números inteiros vão para o desenho: sem vírgula decimal."""

from dataclasses import dataclass, field
from typing import Any

from apps.dominio.dinheiro import escrever_reais

# Medidas do desenho. O texto continua legível em tela de 320 px.
LARGURA, ALTURA = 280, 168
TOPO, BASE = 22, 146
ESQUERDA, DIREITA = 4, 276


@dataclass
class Grafico:
    modelo: str  # colunas, linha ou barras
    titulo: str
    dados: dict[str, Any]
    cabecalho: list[str] = field(default_factory=list)
    linhas: list[list[str]] = field(default_factory=list)  # os mesmos números, em tabela
    legenda: list[tuple[str, str]] = field(default_factory=list)  # (classe, nome)
    alertas: list[str] = field(default_factory=list)
    nota: str = ""

    @property
    def vazio(self) -> bool:
        return not self.linhas


def curto(centavos: int) -> str:
    """Valor resumido para o eixo."""
    sinal = "-" if centavos < 0 else ""
    reais = abs(centavos) // 100
    for tamanho, nome in ((1_000_000, "mi"), (1_000, "mil")):
        if reais >= tamanho:
            decimos = reais * 10 // tamanho
            inteiro, resto = divmod(decimos, 10)
            return f"{sinal}R$ {inteiro}{f',{resto}' if resto else ''} {nome}"
    return f"{sinal}R$ {reais}"


def teto(valor: int) -> int:
    """Próximo valor redondo: 1, 2, 2,5 ou 5 vezes uma potência de dez."""
    if valor <= 0:
        return 0
    potencia = 1_000  # R$ 10,00: menor escala que faz sentido
    while True:
        for fator in (10, 20, 25, 50):
            if valor <= potencia * fator // 10:
                return potencia * fator // 10
        potencia *= 10


@dataclass(frozen=True)
class Escala:
    """Converte centavos em altura. O zero sempre aparece: coluna cortada engana."""

    minimo: int
    maximo: int

    @classmethod
    def para(cls, valores: list[int]) -> Escala:
        maior, menor = max([0, *valores]), min([0, *valores])
        if maior == menor == 0:
            maior = 1_000
        return cls(-teto(-menor), teto(maior))

    def y(self, valor: int) -> int:
        return BASE - (valor - self.minimo) * (BASE - TOPO) // (self.maximo - self.minimo)

    @property
    def guias(self) -> list[dict]:
        valores = {self.minimo, 0, self.maximo}
        if self.minimo == 0:
            valores.add(self.maximo // 2)
        return [{"y": self.y(v), "texto": curto(v), "zero": v == 0} for v in sorted(valores)]


def reais(valor: int) -> str:
    return escrever_reais(valor)
