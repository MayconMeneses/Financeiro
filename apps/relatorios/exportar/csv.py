"""CSV para planilha em português: ponto e vírgula, vírgula decimal e acentos corretos."""

import csv
import io

from apps.relatorios.base import Tabela, Tipo
from apps.relatorios.exportar.texto import neutralizar

TIPO = "text/csv; charset=utf-8"


def _celula(coluna, valor) -> str:
    if valor is None:
        return ""
    if isinstance(valor, str):
        return neutralizar(valor)
    if coluna.tipo == Tipo.DINHEIRO:  # número, sem separador de milhar e sem apóstrofo
        sinal = "-" if valor < 0 else ""
        return f"{sinal}{abs(valor) // 100},{abs(valor) % 100:02d}"
    if coluna.tipo == Tipo.PERCENTUAL:
        return str(valor)
    return coluna.escrever(valor)


def gerar(titulo: str, filtros: str, tabela: Tabela) -> bytes:
    colunas, linhas, totais = tabela.com_avisos()
    saida = io.StringIO()
    escritor = csv.writer(saida, delimiter=";", lineterminator="\r\n")
    escritor.writerow([c.titulo for c in colunas])
    for valores in [*linhas, *totais]:
        escritor.writerow([_celula(c, v) for c, v in zip(colunas, valores, strict=True)])
    return saida.getvalue().encode("utf-8-sig")
