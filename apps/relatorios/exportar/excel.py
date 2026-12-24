"""Planilha com valores numéricos de verdade. Texto digitado nunca vira fórmula."""

import io
from datetime import date
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.cell import Cell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from apps.relatorios.base import Coluna, Tabela, Tipo
from apps.relatorios.exportar.texto import limpar

TIPO = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
FORMATOS = {
    Tipo.DINHEIRO: '"R$" #,##0.00;[Red]-"R$" #,##0.00',
    Tipo.DATA: "dd/mm/yyyy",
    Tipo.MES: "mm/yyyy",
    Tipo.PERCENTUAL: "0%",
}
VERMELHO, CABECALHO = "9C2F1F", "12443F"


def _texto(folha: Worksheet, linha: int, coluna: int, texto: str) -> Cell:
    celula = folha.cell(linha, coluna)
    celula.value = limpar(texto)
    celula.data_type = "s"  # a biblioteca trataria "=..." como fórmula
    return celula  # type: ignore[return-value]


def _escrever(folha: Worksheet, linha: int, n: int, coluna: Coluna, valor) -> Cell:
    if isinstance(valor, str):
        return _texto(folha, linha, n, valor)
    celula = folha.cell(linha, n)
    if coluna.tipo == Tipo.DINHEIRO or coluna.tipo == Tipo.PERCENTUAL:
        valor = Decimal(valor) / 100
    elif not isinstance(valor, date):
        return _texto(folha, linha, n, str(valor))
    celula.value = valor
    celula.number_format = FORMATOS[coluna.tipo]
    return celula  # type: ignore[return-value]


def gerar(titulo: str, filtros: str, tabela: Tabela) -> bytes:
    colunas, linhas, totais = tabela.com_avisos()
    livro = Workbook()
    folha = livro.worksheets[0]
    folha.title = titulo[:31]
    _texto(folha, 1, 1, titulo).font = Font(bold=True, size=14)
    _texto(folha, 2, 1, filtros)
    for n, coluna in enumerate(colunas, 1):
        celula = _texto(folha, 4, n, coluna.titulo)
        celula.font = Font(bold=True, color="FFFFFF")
        celula.fill = PatternFill("solid", fgColor=CABECALHO)
        celula.alignment = Alignment(horizontal="right" if coluna.numerica else "left")
    n_linha = 5
    com_aviso = colunas[-1].titulo == "Aviso" and len(colunas) > len(tabela.colunas)
    for grupo, negrito in ((linhas, False), (totais, True)):
        for valores in grupo:
            cor = VERMELHO if com_aviso and valores[-1] else None
            for n, (coluna, valor) in enumerate(zip(colunas, valores, strict=True), 1):
                if valor is None:
                    continue
                _escrever(folha, n_linha, n, coluna, valor).font = Font(bold=negrito, color=cor)
            n_linha += 1
    for nota in tabela.notas:
        _texto(folha, n_linha + 1, 1, nota).font = Font(italic=True)
        n_linha += 1
    for n, coluna in enumerate(colunas, 1):
        textos = [coluna.titulo, *(coluna.escrever(v[n - 1]) for v in linhas)]
        largura = min(45, max(len(t) for t in textos) + 3)
        folha.column_dimensions[get_column_letter(n)].width = largura
    folha.freeze_panes = "A5"
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()
