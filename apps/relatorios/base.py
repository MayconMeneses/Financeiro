"""Estrutura comum: tela, CSV, Excel e PDF leem a mesma tabela."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from typing import Any

from apps.dominio.dinheiro import escrever_reais

MESES = (
    "jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez",
)  # fmt: skip


class Tipo(StrEnum):
    TEXTO = "texto"
    DINHEIRO = "dinheiro"
    DATA = "data"
    MES = "mes"
    PERCENTUAL = "percentual"


def nome_do_mes(mes: date) -> str:
    return f"{MESES[mes.month - 1]}/{mes.year}"


@dataclass(frozen=True)
class Coluna:
    titulo: str
    tipo: Tipo = Tipo.TEXTO

    def escrever(self, valor: Any) -> str:
        """Texto para a tela e o PDF. Linha de total traz texto em coluna de outro tipo."""
        if valor is None or isinstance(valor, str):
            return valor or ""
        match self.tipo:
            case Tipo.DINHEIRO:
                return escrever_reais(valor)
            case Tipo.DATA:
                return f"{valor:%d/%m/%Y}"
            case Tipo.MES:
                return nome_do_mes(valor)
            case Tipo.PERCENTUAL:
                return f"{valor}%"
            case _:
                return str(valor)

    @property
    def numerica(self) -> bool:
        return self.tipo in (Tipo.DINHEIRO, Tipo.PERCENTUAL)


@dataclass(frozen=True)
class Linha:
    valores: tuple
    alerta: str = ""  # passou de algum limite: vermelho e por escrito
    alvo: tuple[str, int] | None = None


@dataclass
class Tabela:
    colunas: list[Coluna]
    linhas: list[Linha]
    totais: list[Linha] = field(default_factory=list)
    notas: list[str] = field(default_factory=list)

    def com_avisos(self) -> tuple[list[Coluna], list[tuple], list[tuple]]:
        """Colunas, linhas e totais para arquivo, com os avisos em uma coluna própria."""
        if not any(linha.alerta for linha in [*self.linhas, *self.totais]):
            return self.colunas, [i.valores for i in self.linhas], [i.valores for i in self.totais]
        return (
            [*self.colunas, Coluna("Aviso")],
            [(*i.valores, i.alerta) for i in self.linhas],
            [(*i.valores, i.alerta) for i in self.totais],
        )


@dataclass(frozen=True)
class Relatorio:
    nome: str  # parte do endereço
    titulo: str
    descricao: str
    montar: Callable[[Any, dict], Tabela]
    filtros: tuple[str, ...] = ()
    natureza: str = "despesa"  # das categorias oferecidas no filtro
    futuro: bool = False
    situacoes: tuple[tuple[str, str], ...] = ()


def acima(valor: int) -> str:
    return f"{escrever_reais(valor)} acima do limite" if valor > 0 else ""


def negativo(valor: int, texto: str = "Falta") -> str:
    return f"{texto} {escrever_reais(-valor)}" if valor < 0 else ""


def da_categoria(filtros: dict, categoria) -> bool:
    """A categoria escolhida vale também para as subcategorias dela."""
    escolhida = filtros.get("categoria")
    return not escolhida or escolhida.pk in (categoria.pk, categoria.pai_id)


def confere(filtros: dict, **valores) -> bool:
    return all(filtros.get(nome) in (None, "", valor) for nome, valor in valores.items())
