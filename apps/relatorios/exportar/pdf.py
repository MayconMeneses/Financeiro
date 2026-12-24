"""PDF em A4 deitado. Todo texto digitado é escapado: a biblioteca interpreta marcação."""

import io
from xml.sax.saxutils import escape

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from apps.relatorios.base import Coluna, Tabela
from apps.relatorios.exportar.texto import limpar

TIPO = "application/pdf"
TINTA, SUAVE = colors.HexColor("#1c2623"), colors.HexColor("#55625d")
MARCA, LINHA = colors.HexColor("#12443f"), colors.HexColor("#d8d5c9")
VERMELHO = colors.HexColor("#9c2f1f")

BASE = ParagraphStyle("base", fontName="Helvetica", fontSize=8, leading=10, textColor=TINTA)
TITULO = ParagraphStyle("titulo", BASE, fontName="Helvetica-Bold", fontSize=15, leading=19)
APOIO = ParagraphStyle("apoio", BASE, textColor=SUAVE)
DIREITA = 2


def _estilo(coluna: Coluna, *, negrito=False, cor=TINTA) -> ParagraphStyle:
    return ParagraphStyle(
        "celula", BASE, alignment=DIREITA if coluna.numerica else 0, textColor=cor,
        fontName="Helvetica-Bold" if negrito else "Helvetica",
    )  # fmt: skip


def _paragrafo(texto: str, estilo: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(limpar(texto)), estilo)


def _larguras(colunas: list[Coluna], linhas: list[tuple], disponivel: float) -> list[float]:
    pesos = []
    for n, coluna in enumerate(colunas):
        textos = [coluna.titulo, *(coluna.escrever(v[n]) for v in linhas[:200])]
        pesos.append(min(34, max(9, *(len(t) for t in textos))))
    return [disponivel * p / sum(pesos) for p in pesos]


def _rodape(tela, documento) -> None:
    tela.saveState()
    tela.setFont("Helvetica", 8)
    tela.setFillColor(SUAVE)
    tela.drawRightString(landscape(A4)[0] - 12 * mm, 7 * mm, f"Página {documento.page}")
    tela.restoreState()


def gerar(titulo: str, filtros: str, tabela: Tabela) -> bytes:
    colunas, linhas, totais = tabela.com_avisos()
    com_aviso = len(colunas) > len(tabela.colunas)
    saida = io.BytesIO()
    documento = SimpleDocTemplate(
        saida, pagesize=landscape(A4), title=titulo, author="Financeiro", lang="pt-BR",
        leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm, bottomMargin=14 * mm,
    )  # fmt: skip
    gerado = f"Gerado em {timezone.localtime():%d/%m/%Y às %H:%M}"
    corpo = [[_paragrafo(c.titulo, _estilo(c, negrito=True, cor=colors.white)) for c in colunas]]
    estilos = {
        (n, negrito, alerta): _estilo(c, negrito=negrito, cor=VERMELHO if alerta else TINTA)
        for n, c in enumerate(colunas)
        for negrito in (False, True)
        for alerta in (False, True)
    }
    for grupo, negrito in ((linhas, False), (totais, True)):
        for valores in grupo:
            alerta = com_aviso and bool(valores[-1])
            corpo.append(
                [
                    _paragrafo(c.escrever(v), estilos[n, negrito, alerta])
                    for n, (c, v) in enumerate(zip(colunas, valores, strict=True))
                ]
            )
    quadro = Table(
        corpo, repeatRows=1, colWidths=_larguras(colunas, [*linhas, *totais], documento.width)
    )
    quadro.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), MARCA),
                ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINHA),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    partes = [_paragrafo(titulo, TITULO)]
    if filtros:
        partes.append(_paragrafo(filtros, APOIO))
    partes += [_paragrafo(gerado, APOIO), Spacer(1, 4 * mm), quadro, Spacer(1, 4 * mm)]
    partes += [_paragrafo(nota, APOIO) for nota in tabela.notas]
    documento.build(partes, onFirstPage=_rodape, onLaterPages=_rodape)
    return saida.getvalue()
