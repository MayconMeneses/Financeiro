"""Telas da importação: envio, colunas, prévia, confirmação, volume e isolamento."""

import time

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.despesas.models import Despesa
from apps.importacao import servicos
from apps.importacao.models import LinhaImportacao, LoteImportacao
from tests.apoio import cartao, categoria, nova_despesa, saldo
from tests.test_importacao import HOJE, arquivo, categorizar, preparar

pytestmark = pytest.mark.django_db
COLUNAS = {
    "cabecalho": 1, "data": 0, "descricao": 1, "valor": 2, "ordem": "dma",
    "decimal": "virgula", "sinal": "negativo",
}  # fmt: skip


def enviar(cliente, dados: bytes, nome="extrato.csv", **extra):
    arquivo_enviado = SimpleUploadedFile(nome, dados)
    chave = {"chave": "5a1c5d5e-6f0e-4b7f-9a53-0d2f3f1f7c11"}
    return cliente.post("/importar/", chave | {"arquivo": arquivo_enviado} | extra)


def linha(numero, escolha, **extra) -> dict:
    dados = {
        "escolha": escolha, "categoria": "", "descricao": "Padaria", "data": f"{HOJE}",
        "valor": "-12,50", "forma": "pix",
    } | extra  # fmt: skip
    return {f"l{numero}-{campo}": valor for campo, valor in dados.items()} | {"numero": numero}


def test_percurso_completo(cliente_ana, ana):
    r = enviar(cliente_ana, arquivo(f"{HOJE};Padaria;-12,50", f"{HOJE};Bico;80,00"))
    lote = LoteImportacao.objects.get()
    base = f"/importar/{lote.pk}/"
    assert r.url == base
    assert cliente_ana.get(base).url == f"{base}colunas/"
    assert cliente_ana.get(f"{base}previa/").url == f"{base}colunas/"  # não pula etapa
    assert "Padaria" in cliente_ana.get(f"{base}colunas/").content.decode()
    assert cliente_ana.post(f"{base}colunas/", COLUNAS).url == f"{base}previa/"
    assert "Nada foi lançado ainda" in cliente_ana.get(f"{base}previa/").content.decode()
    pagina = cliente_ana.get(f"{base}confirmar/").content.decode()
    assert "Ver linhas com erro" in pagina  # falta categoria: nem mostra o botão
    assert '<button class="botao">Importar' not in pagina
    cliente_ana.post(f"{base}categoria/", {"categoria": categoria(ana).pk})
    dados = linha(3, "ignorar") | {"acao": "conferir"}
    assert cliente_ana.post(f"{base}previa/", dados).url == f"{base}confirmar/"
    assert "Importar 1 linha<" in cliente_ana.get(f"{base}confirmar/").content.decode()
    assert cliente_ana.post(f"{base}confirmar/").url == base
    despesa = Despesa.objects.get()
    assert f"/despesas/{despesa.pk}/" in cliente_ana.get(base).content.decode()
    assert saldo(ana) == 48_750
    for rota in ("colunas", "previa", "confirmar", "descartar", "categoria"):
        assert cliente_ana.post(f"{base}{rota}/").url == base  # concluída não muda mais
    assert Despesa.objects.count() == 1


@pytest.mark.parametrize(
    ("troca", "campo"),
    [
        ({"data": ""}, "data"), ({"valor": ""}, "valor"), ({"ordem": ""}, "ordem"),
        ({"sinal": ""}, "sinal"), ({"entrada": 1}, "valor"), ({"descricao": 0}, "__all__"),
        ({"valor": 1, "descricao": ""}, "__all__"), ({"data": 99}, "data"),
    ],
)  # fmt: skip
def test_colunas_incoerentes_sao_recusadas(cliente_ana, troca, campo):
    enviar(cliente_ana, arquivo(f"{HOJE};Padaria;-12,50"))
    lote = LoteImportacao.objects.get()
    r = cliente_ana.post(f"/importar/{lote.pk}/colunas/", COLUNAS | troca)
    assert campo in r.context["form"].errors
    lote.refresh_from_db()
    assert lote.estado == "colunas"


def test_corrige_linha_e_mostra_erro_ao_lado(cliente_ana, ana, bruno):
    lote = preparar(ana, f"{HOJE};Padaria;-12,50")
    url = f"/importar/{lote.pk}/previa/"
    r = cliente_ana.post(url, linha(2, "despesa", valor="abc"))
    assert "valor" in r.context["pares"][0][1].errors
    r = cliente_ana.post(url, linha(2, "despesa", categoria=categoria(bruno).pk))
    assert "categoria" in r.context["pares"][0][1].errors
    minha = categoria(ana).pk
    alheia = nova_despesa(bruno, 1_250)
    r = cliente_ana.post(url, linha(2, f"baixar:{alheia.pk}", categoria=minha))
    assert "escolha" in r.context["pares"][0][1].errors
    cliente_ana.post(url, linha(2, "despesa", categoria=minha, valor="-20,00", descricao="Pão"))
    corrigida = LinhaImportacao.objects.get(numero=2)
    assert (corrigida.valor, corrigida.descricao, corrigida.erro) == (-2_000, "Pão", "")
    cliente_ana.post(url, linha(2, "despesa", categoria=minha, valor="20,00"))
    assert "sinal" in LinhaImportacao.objects.get(numero=2).erro


def test_envio_invalido_explica(cliente_ana, ana, bruno):
    assert "Escolha um arquivo" in cliente_ana.post("/importar/", {}).content.decode()
    r = enviar(cliente_ana, b"%PDF-1.4", "a.csv")
    assert "CSV, XLSX ou PDF" in str(r.context["form"].errors)
    r = enviar(cliente_ana, arquivo("x"), cartao=cartao(bruno).pk)
    assert "cartao" in r.context["form"].errors
    r = enviar(cliente_ana, b"a" * (5 * 1024 * 1024 + 1))
    assert "5 MB" in str(r.context["form"].errors)
    assert not LoteImportacao.objects.exists()


def test_conteudo_do_arquivo_nao_vira_codigo_na_tela(cliente_ana, ana):
    lote = preparar(ana, f"{HOJE};<script>alert(1)</script>;-1,00")
    for etapa in ("colunas", "previa"):
        corpo = cliente_ana.get(f"/importar/{lote.pk}/{etapa}/").content
        assert b"<script>alert" not in corpo


def test_arquivo_grande_confirma_em_tempo_razoavel(ana):
    """Volume de meses de extrato, sem travar a tela."""
    lote = preparar(ana, *[f"{HOJE};Compra {n};-{n},00" for n in range(1, 501)])
    categorizar(lote)
    inicio = time.monotonic()
    assert servicos.confirmar(ana, lote.pk, "127.0.0.1") == 0
    demorou = time.monotonic() - inicio
    print(f"500 linhas em {demorou:.1f} s")
    assert demorou < 30
    assert Despesa.objects.count() == 500
