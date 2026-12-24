"""Leitura isolada e interpretação de datas, valores e colunas. Só arquivos fictícios."""

import io
import subprocess
import zipfile
from datetime import date

import pytest
from openpyxl import Workbook
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen.canvas import Canvas

from apps.caixa.servicos import OperacaoInvalida
from apps.importacao import leitura
from apps.importacao.interpretar import ler_data, ler_valor, sugerir
from apps.importacao.leitor_isolado import MAXIMO_DE_LINHAS
from apps.importacao.sigilo import ocultar_cartoes

EXTRATO = "Banco Exemplo;;\nData;Histórico;Valor\n23/12/2026;Padaria;-12,50\n24/12/2026;Pix;80,00\n"


def excel(linhas, **outras) -> bytes:
    livro = Workbook()
    for linha in linhas:
        livro.active.append(linha)
    for nome, conteudo in outras.items():
        livro.create_sheet(nome).append(conteudo)
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()


def pdf(linhas, senha=None) -> bytes:
    saida = io.BytesIO()
    tela = Canvas(saida)
    for n, linha in enumerate(linhas):
        tela.drawString(40, 800 - 20 * n, linha)
    tela.showPage()
    tela.save()
    if not senha:
        return saida.getvalue()
    fechado, escritor = io.BytesIO(), PdfWriter(clone_from=PdfReader(saida))
    escritor.encrypt(senha, algorithm="RC4-128")
    escritor.write(fechado)
    return fechado.getvalue()


@pytest.mark.parametrize("codigo", ["utf-8", "utf-8-sig", "cp1252", "utf-16"])
def test_csv_em_varias_codificacoes(codigo):
    formato, linhas, _ = leitura.ler("extrato.csv", EXTRATO.encode(codigo))
    assert formato == "csv"
    assert linhas[1] == ["Data", "Histórico", "Valor"]
    assert linhas[2] == ["23/12/2026", "Padaria", "-12,50"]


def test_csv_com_virgula_aspas_e_quebra_dentro_do_campo():
    texto = 'date,title,amount\n2026-12-23,"Loja, ""X""\nfilial",1234.56\n'
    lida = leitura.ler("f.csv", texto.encode())[1][1]
    assert lida == [
        "2026-12-23",
        'Loja, "X" filial',
        "1234.56",
    ]


def test_excel_le_datas_e_valores_e_avisa_outras_abas():
    dados = excel([["Data", "Descrição", "Valor"], [date(2026, 12, 23), "Feira", -10.5]], B=["x"])
    formato, linhas, aviso = leitura.ler("a.xlsx", dados)
    assert (formato, linhas[1]) == ("xlsx", ["2026-12-23", "Feira", "-10.50"])
    assert "2 abas" in aviso


def test_pdf_com_texto_vira_linhas_e_avisa_o_que_ficou_fora():
    dados = pdf(["Banco Exemplo extrato da conta de dezembro",
                 "23/12/2026  Padaria Central  -12,50",
                 "24/12/2026  Pix recebido  80,00  1.067,50", "Saldo do dia 1.067,50"])  # fmt: skip
    _, linhas, aviso = leitura.ler("e.pdf", dados)
    assert linhas[1] == ["23/12/2026", "Padaria Central", "-12,50", ""]
    assert linhas[2] == ["24/12/2026", "Pix recebido", "80,00", "1.067,50"]
    assert aviso.startswith("1 linha")


@pytest.mark.parametrize(
    ("nome", "dados", "trecho"),
    [
        ("vazio.csv", b"", "vazio"),
        ("branco.csv", b"\n \n", "vazio"),
        ("a.exe", b"MZ", "CSV, XLSX ou PDF"),
        ("a.csv", b"%PDF-1.4", "CSV, XLSX ou PDF"),
        ("a.xlsx", b"nao sou planilha", "CSV, XLSX ou PDF"),
        ("a.xlsx", b"PK\x03\x04quebrado", "corrompido"),
        ("a.csv", b"\x00\x01\x02" * 50, "não é um CSV"),
        ("a.csv", b"1;2\n" * (MAXIMO_DE_LINHAS + 1), "Divida por período"),
        ("a.csv", b";" * 60 + b"x", "colunas"),
    ],
)
def test_arquivo_ruim_e_recusado_com_explicacao(nome, dados, trecho):
    with pytest.raises(OperacaoInvalida, match=trecho):
        leitura.ler(nome, dados)


def test_pdf_digitalizado_ou_com_senha_e_recusado():
    with pytest.raises(OperacaoInvalida, match="imagem digitalizada"):
        leitura.ler("foto.pdf", pdf([]))
    with pytest.raises(OperacaoInvalida, match="tem senha"):
        leitura.ler("fechado.pdf", pdf(["23/12/2026 X 1,00"], senha="ficticia"))


def test_planilha_que_explode_ao_abrir_e_recusada():
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as pacote:
        pacote.writestr("xl/worksheets/sheet1.xml", b"0" * (61 * 1024 * 1024))
    assert len(saida.getvalue()) < 100_000
    with pytest.raises(OperacaoInvalida, match="grande demais"):
        leitura.ler("bomba.xlsx", saida.getvalue())


def test_leitor_travado_e_encerrado_no_tempo_maximo(monkeypatch, tmp_path):
    lento = tmp_path / "lento.py"
    lento.write_text("import time\ntime.sleep(60)\n")
    monkeypatch.setattr(leitura, "LEITOR", lento)
    monkeypatch.setattr(leitura, "SEGUNDOS", 1)
    with pytest.raises(OperacaoInvalida, match="demorou demais"):
        leitura.ler("a.csv", b"a;b")


def test_leitor_nao_recebe_segredos(monkeypatch):
    monkeypatch.setenv("FIN_SEGREDO_FICTICIO", "x")
    vistos = {}
    original = subprocess.run

    def espiar(*args, **kwargs):
        vistos.update(kwargs["env"])
        return original(*args, **kwargs)

    monkeypatch.setattr(subprocess, "run", espiar)
    leitura.ler("a.csv", b"a;b")
    assert set(vistos) <= set(leitura.HERDADAS)


@pytest.mark.parametrize(
    ("texto", "decimal", "centavos"),
    [
        ("1.234,56", "virgula", 123_456), ("R$ 10", "virgula", 1_000), ("-0,5", "virgula", -50),
        ("50,00-", "virgula", -5_000), ("(7,00)", "virgula", -700), ("12,00 D", "virgula", -1_200),
        ("12,00 C", "virgula", 1_200), ("1,234.56", "ponto", 123_456), ("-3.2", "ponto", -320),
    ],
)  # fmt: skip
def test_valores(texto, decimal, centavos):
    assert ler_valor(texto, decimal) == centavos


@pytest.mark.parametrize("texto", ["", "abc", "1,234.56", "12,345", "1.23.4", "--5", "9" * 20])
def test_valor_duvidoso_e_recusado(texto):
    with pytest.raises(ValueError, match="alor"):
        ler_valor(texto, "virgula")


def test_datas():
    assert ler_data("03/04/2026", "dma") == date(2026, 4, 3)
    assert ler_data("03/04/26", "mda") == date(2026, 3, 4)
    assert ler_data("2026-04-03 10:20", "dma") == date(2026, 4, 3)
    assert ler_data("03/04", "dma", 2025) == date(2025, 4, 3)
    for ruim in ("31/02/2026", "03/04", "ontem", ""):
        with pytest.raises(ValueError, match="ata"):
            ler_data(ruim, "dma")


def test_sugere_colunas_mas_nao_adivinha_formato_ambiguo():
    linhas = leitura.ler("e.csv", EXTRATO.encode())[1]
    mapa = sugerir(linhas, cartao=False)
    assert mapa["cabecalho"] == 2
    assert [mapa[c] for c in ("data", "descricao", "valor")] == [0, 1, 2]
    assert [mapa[c] for c in ("ordem", "decimal", "sinal")] == ["dma", "virgula", "negativo"]
    duvida = [["Data", "Título", "Valor"], ["03/04/2026", "A", "10,00"]]
    assert sugerir(duvida, cartao=False)["ordem"] == ""
    assert sugerir(duvida, cartao=False)["sinal"] == ""
    assert sugerir(duvida, cartao=True)["sinal"] == "positivo"
    assert sugerir([["Data", "Valor"], ["23/12", "1,00"]], cartao=True)["falta_ano"]


def test_numero_completo_de_cartao_e_ocultado():
    assert ocultar_cartoes("COMPRA 4111 1111 1111 1111 SP") == "COMPRA •••• 1111 SP"
    assert ocultar_cartoes("PIX 4111-1111-1111-1111") == "PIX •••• 1111"
    for colado in ("X 4111 1111 1111 1111 23/12", "12 4111111111111111", "4111111111111111.00"):
        assert "11111111" not in ocultar_cartoes(colado).replace(" ", "")
        assert "••••" in ocultar_cartoes(colado)
    assert ocultar_cartoes("Protocolo 1000000000001") == "Protocolo 1000000000001"
