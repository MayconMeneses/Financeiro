"""Os arquivos são relidos: valem os números e os textos que saíram, não o que foi mandado."""

import csv
import io
from datetime import date
from pathlib import Path

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from apps.auditoria.models import Evento
from apps.relatorios.base import Coluna, Linha, Tabela, Tipo
from apps.relatorios.catalogo import RELATORIOS
from apps.relatorios.exportar import csv as saida_csv
from apps.relatorios.exportar import excel, pdf
from tests.apoio import cartao, nova_compra, nova_despesa, nova_receita, orcar, pagar, receber
from tests.conftest import entrar

pytestmark = pytest.mark.django_db
PERIGOSOS = ["=1+1", "+55 11", "-10 de desconto", "@SOMA(A1)", "\t=1+1", "\r=1+1", "＝1+1"]


def ler_csv(dados: bytes) -> list[list[str]]:
    assert dados.startswith(b"\xef\xbb\xbf")  # o Excel só acerta os acentos com esta marca
    return list(csv.reader(io.StringIO(dados.decode("utf-8-sig")), delimiter=";"))


def ler_pdf(dados: bytes) -> str:
    return "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(dados)).pages)


def tabela(*nomes) -> Tabela:
    linhas = [Linha((n, -123_456, date(2026, 12, 23), 85)) for n in nomes]
    tipos = (Tipo.TEXTO, Tipo.DINHEIRO, Tipo.DATA, Tipo.PERCENTUAL)
    colunas = [Coluna(n, t) for n, t in zip(("Nome", "Valor", "Data", "Feito"), tipos, strict=True)]
    return Tabela(colunas, linhas, [Linha(("Total", -123_456, None, None), alerta="Falta")])


def test_csv_neutraliza_formula_e_mantem_numero():
    linhas = ler_csv(saida_csv.gerar("T", "", tabela(*PERIGOSOS, 'Pão; "manhã"')))
    assert linhas[0] == ["Nome", "Valor", "Data", "Feito", "Aviso"]
    for linha in linhas[1:-2]:
        assert linha[0].startswith("'"), linha
        assert linha[1:4] == ["-1234,56", "23/12/2026", "85"]
    assert linhas[-2][0] == 'Pão; "manhã"'
    assert linhas[-1] == ["Total", "-1234,56", "", "", "Falta"]


def test_excel_tem_numero_de_verdade_e_nenhuma_formula():
    dados = excel.gerar("T", "filtro", tabela(*PERIGOSOS, "com\x07controle"))
    folha = load_workbook(io.BytesIO(dados)).worksheets[0]
    linhas = list(folha.iter_rows(min_row=5, max_row=12))
    for celulas in linhas:
        assert celulas[0].data_type == "s"
        assert celulas[1].data_type == "n"
        assert round(celulas[1].value * 100) == -123_456
        assert celulas[2].value.date() == date(2026, 12, 23)
        assert celulas[3].value == 0.85
    assert linhas[0][0].value == "=1+1"
    assert linhas[-1][0].value == "comcontrole"
    assert not [c for linha in folha.iter_rows() for c in linha if c.data_type == "f"]


def test_pdf_escapa_marcacao_e_repete_o_cabecalho():
    nomes = ["<img src='file:///c:/x.png'/>", "<b>João & Maria", "ação 🎁"] * 40
    dados = pdf.gerar("Relatório de ação", "Período", tabela(*nomes))
    leitor = PdfReader(io.BytesIO(dados))
    assert len(leitor.pages) > 1
    texto = ler_pdf(dados)
    assert "<b>João & Maria" in texto
    assert "<img" in texto
    assert "-R$ 1.234,56" in texto
    assert "Relatório de ação" in texto
    assert texto.count("Feito") == len(leitor.pages)


@pytest.fixture
def contas(ana):
    orcar(ana, "Moradia", 5_000)
    pagar(ana, nova_despesa(ana, 12_345, descricao="=HYPERLINK(1)"), 2_345)
    nova_compra(ana, 30_000, 3, descricao="Fogão")
    receber(ana, nova_receita(ana, 90_000), 40_000)
    return ana


@pytest.mark.parametrize("nome", RELATORIOS)
def test_tela_e_arquivos_trazem_os_mesmos_totais(cliente_ana, contas, nome):
    tela = cliente_ana.get(f"/relatorios/{nome}/")
    assert tela.status_code == 200
    totais = [[c["texto"] for c in t["celulas"]] for t in tela.context.get("totais", [])]
    baixados = {
        f: cliente_ana.get(f"/relatorios/{nome}/arquivo/{f}/") for f in ("csv", "excel", "pdf")
    }
    for resposta in baixados.values():
        assert resposta.status_code == 200
        assert "attachment" in resposta["Content-Disposition"]
        assert "no-store" in resposta["Cache-Control"]
    no_csv = ler_csv(baixados["csv"].content)
    folha = load_workbook(io.BytesIO(baixados["excel"].content)).worksheets[0]
    na_planilha = [
        f"{abs(c.value):.2f}".replace(".", ",")
        for linha in folha.iter_rows(min_row=5)
        for c in linha
        if c.data_type == "n" and c.value is not None
    ]
    no_pdf = ler_pdf(baixados["pdf"].content).replace("\n", "")
    for esperado, lido in zip(totais, no_csv[len(no_csv) - len(totais) :], strict=True):
        for texto, celula in zip(esperado, lido, strict=False):
            if "R$" in texto:
                numero = texto.replace("R$ ", "").replace(".", "")
                assert celula == numero
                assert numero.removeprefix("-") in na_planilha
                assert texto in no_pdf


def test_exportacao_respeita_filtro_e_fica_na_auditoria(cliente_ana, contas):
    url = "/relatorios/despesas/arquivo/csv/?forma=credito&cartao="
    linhas = ler_csv(cliente_ana.get(url + str(cartao(contas).pk)).content)
    assert [linha[1] for linha in linhas[1:-1]] == ["Fogão (1/3)"]
    evento = Evento.objects.get(operacao="relatorio.exportado")
    assert evento.usuario == contas
    assert evento.depois["relatorio"] == "despesas"
    assert "Fogão" not in str(evento.depois)


def test_filtro_errado_nao_gera_arquivo(cliente_ana, contas, bruno):
    alheio = cartao(bruno).pk
    for consulta in (f"cartao={alheio}", "de=2026-13", "situacao=x", "de=2026-12&ate=2026-11"):
        tela = cliente_ana.get(f"/relatorios/despesas/?{consulta}")
        assert tela.context["form"].errors
        assert "linhas" not in tela.context
        r = cliente_ana.get(f"/relatorios/despesas/arquivo/csv/?{consulta}")
        assert r.status_code == 302
    assert cliente_ana.get("/relatorios/nada/").status_code == 404
    assert cliente_ana.get("/relatorios/despesas/arquivo/exe/").status_code == 404


def test_relatorio_nao_mostra_nada_de_outra_pessoa(cliente_ana, contas, bruno):
    nova_despesa(bruno, 777, descricao="Segredo")
    receber(bruno, nova_receita(bruno, 888, descricao="Segredo"), 888)
    nova_compra(bruno, 999, 3, descricao="Segredo")
    for nome in RELATORIOS:
        assert "Segredo" not in cliente_ana.get(f"/relatorios/{nome}/").content.decode()


def test_relatorio_aberto_primeiro_ja_prepara_os_dados(contas):
    """O valor não pode depender de a pessoa ter passado antes pela tela inicial."""
    from apps.recorrencias.models import Recorrencia
    from tests.apoio import categoria, hoje

    Recorrencia.objects.create(
        usuario=contas, descricao="Aluguel", categoria=categoria(contas), tipo="fixa",
        valor=70_000, forma="boleto", frequencia="mensal", primeira=hoje(),
        responsabilidade="pessoal",
    )  # fmt: skip
    cliente = entrar()[0]
    primeiro = cliente.get("/relatorios/despesas/").context["totais"]
    cliente.get("/")
    assert cliente.get("/relatorios/despesas/").context["totais"] == primeiro
    assert "Aluguel" in cliente.get("/relatorios/despesas/").content.decode()


def test_nenhum_modulo_abre_imagens():
    """O pillow 13.0.0 tem falha sem correção (CVE-2026-137940) em ImageMath. Não a alcançamos."""
    codigo = [p.read_text(encoding="utf-8") for p in Path("apps").rglob("*.py")]
    assert len(codigo) > 100
    assert not [c for c in codigo if "PIL" in c or "drawImage" in c or "ImageReader" in c]
