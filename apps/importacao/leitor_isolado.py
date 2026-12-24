"""Lê o arquivo em um processo separado, sem Django, sem segredos e sem banco.

Recebe os bytes pela entrada padrão e devolve JSON: {"linhas": [[texto, ...]], "aviso": ""} ou
{"erro": "mensagem"}. Quem chama define o tempo máximo e encerra o processo.
"""

import csv
import io
import json
import re
import sys
import zipfile
from datetime import date, datetime

MAXIMO_DE_LINHAS, MAXIMO_DE_COLUNAS, MAXIMO_DE_TEXTO = 1500, 40, 300
MAXIMO_DESCOMPACTADO = 60 * 1024 * 1024
MAXIMO_DE_PAGINAS = 80
CONTROLE = re.compile(r"[\x00-\x1f\x7f-\x9f]+")
VALOR = r"[-+(]?\s?(?:R\$)?\s?[-+]?\d[\d.]*,\d{2}\)?\s?[-+]?(?:\s?[DC]\b)?"
NO_PDF = re.compile(
    rf"^\s*(\d{{1,4}}[/.-]\d{{1,2}}(?:[/.-]\d{{2,4}})?)\s+(\S.*?)\s+({VALOR})(?:\s+({VALOR}))?\s*$"
)


class Recusado(Exception):
    pass


def ler_csv(dados: bytes) -> tuple[list, str]:
    if b"\x00" in dados[:4096] and not dados.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise Recusado("O arquivo não é um CSV de texto.")
    if dados.startswith((b"\xff\xfe", b"\xfe\xff")):
        texto = dados.decode("utf-16", errors="replace")
    else:
        try:
            texto = dados.decode("utf-8-sig")
        except UnicodeDecodeError:
            texto = dados.decode("cp1252", errors="replace")
    amostra = [linha for linha in texto.splitlines() if linha.strip()][:30]
    # O separador certo é o que divide mais linhas na mesma quantidade de colunas.
    notas = {}
    for separador in ";\t,|":
        contagens = [len(c) for c in csv.reader(amostra, delimiter=separador)]
        comum = max(set(contagens), key=lambda n: (contagens.count(n), n), default=1)
        notas[separador] = contagens.count(comum) if comum > 1 else 0
    separador = max(notas, key=lambda s: notas[s])
    return list(csv.reader(io.StringIO(texto, newline=""), delimiter=separador)), ""


def _celula(valor) -> str:
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return "sim" if valor else "não"
    if isinstance(valor, datetime | date):
        return f"{valor:%Y-%m-%d}"
    if isinstance(valor, float):
        return f"{valor:.2f}"
    return str(valor)


def ler_excel(dados: bytes) -> tuple[list, str]:
    from openpyxl import load_workbook

    with zipfile.ZipFile(io.BytesIO(dados)) as pacote:
        if sum(i.file_size for i in pacote.infolist()) > MAXIMO_DESCOMPACTADO:
            raise Recusado("A planilha é grande demais depois de aberta.")
    livro = load_workbook(io.BytesIO(dados), read_only=True, data_only=True)
    cheias = []
    for folha in livro.worksheets:
        linhas = []
        for linha in folha.iter_rows(max_col=MAXIMO_DE_COLUNAS, values_only=True):
            textos = [_celula(v) for v in linha]
            if any(textos):
                linhas.append(textos)
            if len(linhas) > MAXIMO_DE_LINHAS:
                break
        if linhas:
            cheias.append((folha.title, linhas))
    if not cheias:
        return [], ""
    aviso = ""
    if len(cheias) > 1:
        aviso = f"A planilha tem {len(cheias)} abas com dados. Só a aba “{cheias[0][0]}” foi lida."
    return cheias[0][1], aviso


def ler_pdf(dados: bytes) -> tuple[list, str]:
    from pypdf import PdfReader

    leitor = PdfReader(io.BytesIO(dados))
    if leitor.is_encrypted:
        raise Recusado("O PDF tem senha. Baixe uma versão sem senha no aplicativo do banco.")
    if len(leitor.pages) > MAXIMO_DE_PAGINAS:
        raise Recusado(f"O PDF passa de {MAXIMO_DE_PAGINAS} páginas.")
    textos = [p.extract_text(extraction_mode="layout") or "" for p in leitor.pages]
    if sum(len(t.split()) for t in textos) < 10:
        raise Recusado(
            "Este PDF parece ser uma imagem digitalizada, sem texto para ler. "
            "Use o CSV ou o Excel do banco."
        )
    linhas, fora = [["Data", "Descrição", "Valor", "Segundo valor"]], 0
    for linha in "\n".join(textos).splitlines():
        if achado := NO_PDF.match(linha):
            linhas.append([(g or "").strip() for g in achado.groups()])
        elif re.search(r",\d{2}\b", linha):
            fora += 1
    if len(linhas) == 1:
        raise Recusado("Não encontrei linhas com data e valor neste PDF. Use o CSV ou o Excel.")
    aviso = f"{fora} linhas do PDF têm valor, mas sem data, e ficaram de fora." if fora else ""
    return linhas, aviso


LEITORES = {"csv": ler_csv, "xlsx": ler_excel, "pdf": ler_pdf}


def limitar(linhas: list) -> list[list[str]]:
    limpas = [
        [" ".join(CONTROLE.sub(" ", c).split())[:MAXIMO_DE_TEXTO] for c in linha]
        for linha in linhas
    ]
    limpas = [linha for linha in limpas if any(linha)]
    if not limpas:
        raise Recusado("O arquivo está vazio.")
    if len(limpas) > MAXIMO_DE_LINHAS:
        raise Recusado(f"O arquivo passa de {MAXIMO_DE_LINHAS} linhas. Divida por período.")
    largura = max(n for linha in limpas for n, c in enumerate(linha, 1) if c)
    if largura > MAXIMO_DE_COLUNAS:
        raise Recusado(f"O arquivo passa de {MAXIMO_DE_COLUNAS} colunas.")
    return [(linha + [""] * largura)[:largura] for linha in limpas]


def principal(formato: str) -> dict:
    try:
        linhas, aviso = LEITORES[formato](sys.stdin.buffer.read())
        return {"linhas": limitar(linhas), "aviso": aviso}
    except Recusado as erro:
        return {"erro": str(erro)}
    except Exception:  # noqa: BLE001 - arquivo malformado pode falhar de qualquer jeito
        return {"erro": "Não consegui ler o arquivo. Ele pode estar corrompido."}


if __name__ == "__main__":
    sys.stdout.buffer.write(json.dumps(principal(sys.argv[1])).encode())
