import pytest
from cryptography.exceptions import InvalidTag
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.comprovantes.models import Comprovante, ComprovanteConteudo
from apps.comprovantes.servicos import abrir, limpar_nome
from tests.apoio import nova_despesa, pagar, saldo

pytestmark = pytest.mark.django_db
PDF = b"%PDF-1.7 conteudo ficticio do comprovante"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 50


def enviar(cliente, alvo, dados=PDF, nome="recibo.pdf"):
    arquivo = SimpleUploadedFile(nome, dados)
    return cliente.post("/comprovantes/enviar/", {"alvo": alvo, "arquivo": arquivo}, follow=True)


def test_guarda_cifrado_no_banco_e_devolve_igual(cliente_ana, ana):
    despesa = nova_despesa(ana)
    assert "Comprovante anexado" in enviar(cliente_ana, f"despesa:{despesa.pk}").content.decode()
    assert b"ficticio" not in bytes(ComprovanteConteudo.objects.get().cifrado)
    r = cliente_ana.get(f"/comprovantes/{Comprovante.objects.get().pk}/")
    assert r.content == PDF
    assert r["Content-Type"] == "application/pdf"
    assert r["Content-Disposition"].startswith("attachment")
    assert "no-store" in r["Cache-Control"]
    assert saldo(ana) == 50_000


def test_imagem_abre_na_tela_e_pagamento_aceita_anexo(cliente_ana, ana):
    pagamento = pagar(ana, nova_despesa(ana), 20_000)
    enviar(cliente_ana, f"pagamento:{pagamento.pk}", PNG, "foto.png")
    r = cliente_ana.get(f"/comprovantes/{Comprovante.objects.get().pk}/")
    assert r["Content-Disposition"].startswith("inline")


@pytest.mark.parametrize(
    ("dados", "nome"),
    [
        (b"MZ executavel", "nota.pdf"),
        (PDF, "nota.exe"),
        (PDF, "nota.png"),
        (b"<svg onload=alert(1)>", "x.svg"),
        (b"%PDF-" + b"0" * (10 * 1024 * 1024), "grande.pdf"),
        (b"", "vazio.pdf"),
    ],
)
def test_recusa_arquivo_invalido(cliente_ana, ana, dados, nome):
    r = enviar(cliente_ana, f"despesa:{nova_despesa(ana).pk}", dados, nome)
    assert r.status_code == 200
    assert "error" in {m.level_tag for m in r.context["messages"]}
    assert not Comprovante.objects.exists()


def test_arquivo_repetido(cliente_ana, ana):
    um, outro = nova_despesa(ana), nova_despesa(ana)
    enviar(cliente_ana, f"despesa:{um.pk}")
    assert "já está anexado aqui" in enviar(cliente_ana, f"despesa:{um.pk}").content.decode()
    assert (
        "mesmo arquivo já foi enviado"
        in enviar(cliente_ana, f"despesa:{outro.pk}").content.decode()
    )
    assert Comprovante.objects.count() == 2


def test_conteudo_trocado_no_banco_e_detectado(cliente_ana, ana):
    despesa = nova_despesa(ana)
    enviar(cliente_ana, f"despesa:{despesa.pk}")
    enviar(cliente_ana, f"despesa:{despesa.pk}", PNG, "b.png")
    a, b = ComprovanteConteudo.objects.order_by("pk")
    ComprovanteConteudo.objects.filter(pk=a.pk).update(cifrado=b.cifrado)
    with pytest.raises(InvalidTag):
        abrir(Comprovante.objects.get(pk=a.pk))


def test_nome_perigoso_e_limpo():
    assert limpar_nome("..\\..\\win/../a<b>\r\n.pdf") == "a_b___.pdf"
    assert limpar_nome("...") == "comprovante"
