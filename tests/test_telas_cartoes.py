from datetime import timedelta
from uuid import uuid4

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.cartoes.models import Antecipacao, Cartao, Compra
from apps.cartoes.servicos import antecipacao
from apps.despesas.models import Despesa
from apps.nucleo.tempo import hoje
from apps.recorrencias import servicos as recorrencias
from apps.recorrencias.models import Recorrencia
from tests.apoio import cartao, categoria, nova_compra, obrigacao, pagar_fatura, saldo

pytestmark = pytest.mark.django_db


def compra(usuario, **troca):
    return {
        "chave": uuid4(), "descricao": "Mercado", "valor_total": "300", "parcelas_total": 1,
        "cartao": cartao(usuario).pk, "categoria": categoria(usuario).pk, "data": hoje(),
        "primeira": "", "responsabilidade": "pessoal",
    } | troca  # fmt: skip


def test_cria_inter_e_nubank_uma_vez(cliente_ana, ana):
    assert "Cadastrar Inter e Nubank" in cliente_ana.get("/cartoes/").content.decode()
    for _ in range(2):
        cliente_ana.post("/cartoes/iniciais/")
    dias = Cartao.objects.values_list("nome", "dia_fechamento", "dia_vencimento")
    assert set(dias) == {("Inter", 24, 1), ("Nubank", 1, 7)}
    assert cliente_ana.get("/cartoes/").status_code == 200


def test_compra_e_pagamento_pela_tela(cliente_ana, ana):
    dados = compra(ana)
    for _ in range(2):  # o segundo envio é o mesmo formulário
        assert cliente_ana.post("/cartoes/compras/nova/", dados).status_code == 302
    assert (Compra.objects.count(), saldo(ana), obrigacao(ana)) == (1, 50_000, 30_000)
    fatura = Compra.objects.get().parcelas.get().fatura
    pagamento = {"chave": uuid4(), "valor": "300,01", "data": hoje(), "forma": "pix"}
    r = cliente_ana.post(f"/cartoes/faturas/{fatura.pk}/pagar/", pagamento)
    assert r.context["form"].errors["valor"]
    cliente_ana.post(f"/cartoes/faturas/{fatura.pk}/pagar/", pagamento | {"valor": "300"})
    assert (saldo(ana), obrigacao(ana), Despesa.objects.count()) == (20_000, 0, 0)


@pytest.mark.parametrize(
    ("troca", "campo"),
    [
        ({"parcelas_total": 0}, "parcelas_total"),
        ({"parcelas_total": 100}, "parcelas_total"),
        ({"valor_total": "0"}, "valor_total"),
        ({"valor_total": "0,02", "parcelas_total": 3}, "primeira"),
        ({"data": hoje() + timedelta(days=1)}, "data"),
        ({"data": hoje() - timedelta(days=120)}, "primeira"),
        ({"primeira": "2020-01"}, "primeira"),
        ({"observacoes": "meu cartão 4111 1111 1111 1111"}, "observacoes"),
        ({"cartao": 999999}, "cartao"),
    ],
)
def test_recusa_compra_invalida(cliente_ana, ana, troca, campo):
    r = cliente_ana.post("/cartoes/compras/nova/", compra(ana, **troca))
    assert r.context["form"].errors[campo]
    assert not Compra.objects.exists()


def test_cartao_de_outra_pessoa_e_recusado(cliente_ana, ana, bruno):
    r = cliente_ana.post("/cartoes/compras/nova/", compra(ana, cartao=cartao(bruno).pk))
    assert r.context["form"].errors["cartao"]


def test_parcelamento_existente_e_edicao(cliente_ana, ana):
    dados = compra(
        ana, valor_total="1.250", parcelas_total=12, pagas_antes=4, valor_parcela="100",
        primeira=f"{hoje():%Y}-12" if hoje().month < 12 else f"{hoje().year + 1}-02", data="",
    )  # fmt: skip
    r = cliente_ana.post("/cartoes/parcelamentos/existente/", dados, follow=True)
    pagina = r.content.decode()
    assert "não dá o total original" in pagina
    assert "Não informada" in pagina
    assert obrigacao(ana) == 80_000
    pagina = cliente_ana.get("/cartoes/parcelamentos/").content.decode()
    assert "4 pagas, 8 restantes" in pagina
    assert "R$ 400,00" in pagina  # já pago
    url = f"/cartoes/compras/{Compra.objects.get().pk}/editar/"
    inicial = cliente_ana.get(url).context["form"].initial
    assert inicial["primeira"] == dados["primeira"]
    cliente_ana.post(url, dados | {"chave": uuid4(), "pagas_antes": 6})
    assert obrigacao(ana) == 60_000
    r = cliente_ana.post(url, dados | {"pagas_antes": 12})
    assert r.context["form"].errors["pagas_antes"]


def test_editar_com_pagamento_so_mostra_textos(cliente_ana, ana):
    c = nova_compra(ana)
    pagar_fatura(ana, c.parcelas.get().fatura, 100)
    url = f"/cartoes/compras/{c.pk}/editar/"
    assert "valor_total" not in cliente_ana.get(url).context["form"].fields
    dados = compra(ana, descricao="Feira", valor_total="1")
    assert cliente_ana.post(url, dados).status_code == 302
    c.refresh_from_db()
    assert (c.descricao, c.valor_total, c.cartao_id) == ("Feira", 30_000, cartao(ana).pk)


def test_antecipar_exige_ver_a_simulacao_e_confirmar(cliente_ana, ana):
    c = nova_compra(ana, 80_000, 8)
    url = f"/cartoes/compras/{c.pk}/antecipar/"
    dados = {
        "chave": uuid4(), "parcelas": [7, 8], "valor": "185", "origem": "banco",
        "consultado_em": hoje(), "modo": "hora", "forma": "pix", "acao": "simular",
    }  # fmt: skip
    r = cliente_ana.post(url, dados)
    assert r.context["resultado"].economia == 1_500
    assert not Antecipacao.objects.exists()
    visto = {"simulado": r.context["simulado"], "acao": "confirmar"}
    recusas = [
        ({}, "Marque que você já"),
        ({"realizada": "sim", "valor": "10"}, "Você mudou os dados"),
        ({"realizada": "sim", "simulado": ""}, "Você mudou os dados"),
    ]
    for troca, texto in recusas:
        assert texto in cliente_ana.post(url, dados | visto | troca).content.decode()
    r = cliente_ana.post(url, dados | {"origem": "estimativa"})
    troca = {"simulado": r.context["simulado"], "origem": "estimativa", "realizada": "sim"}
    assert "use o valor informado" in cliente_ana.post(url, dados | visto | troca).content.decode()
    assert not Antecipacao.objects.exists()
    cliente_ana.post(url, dados | visto | {"realizada": "sim"})
    assert (saldo(ana), obrigacao(ana)) == (31_500, 60_000)


def test_antecipar_mais_caro_e_apertado_avisa(cliente_ana, ana):
    c = nova_compra(ana, 80_000, 8)
    dados = {
        "chave": uuid4(), "parcelas": [8], "valor": "600", "origem": "banco",
        "consultado_em": hoje() - timedelta(days=3), "modo": "hora", "forma": "pix",
    }  # fmt: skip
    pagina = cliente_ana.post(f"/cartoes/compras/{c.pk}/antecipar/", dados).content.decode()
    assert "Antecipar custa a mais" in pagina
    assert "acima do limite até o próximo recebimento" in pagina
    assert "O banco pode ter mudado" in pagina


def test_limite_estourado_em_vermelho(cliente_ana, ana):
    c = nova_compra(ana, 30_000)
    Cartao.objects.filter(pk=c.cartao_id).update(limite=20_000)
    assert "R$ 100,00 acima do limite" in cliente_ana.get("/cartoes/").content.decode()


def test_estorno_ajuste_e_paginas(cliente_ana, ana):
    c = nova_compra(ana, 30_000)
    fatura = c.parcelas.get().fatura
    base = f"/cartoes/compras/{c.pk}"
    r = cliente_ana.post(f"{base}/estornar/", {"chave": uuid4(), "valor": "301"})
    assert r.context["form"].errors["valor"]
    cliente_ana.post(f"{base}/estornar/", {"chave": uuid4(), "valor": "50"})
    ajuste = {"chave": uuid4(), "tipo": "encargo", "valor": "10", "descricao": ""}
    cliente_ana.post(f"/cartoes/faturas/{fatura.pk}/incluir/", ajuste)
    assert obrigacao(ana) == 26_000
    for url in (
        base, f"/cartoes/faturas/{fatura.pk}", f"/cartoes/{c.cartao_id}", "/cartoes/compras",
        "/cartoes",
    ):  # fmt: skip
        assert cliente_ana.get(f"{url}/").status_code == 200, url
    for estranho in ("?q=%00", "?cartao=abc", "?cartao=999", "?q=%25"):
        assert cliente_ana.get(f"/cartoes/compras/{estranho}").status_code == 200


def test_assinatura_pela_tela(cliente_ana, ana):
    dados = {
        "chave": uuid4(), "descricao": "Streaming", "valor": "40", "frequencia": "mensal",
        "categoria": categoria(ana).pk, "forma": f"cartao:{cartao(ana).pk}", "primeira": hoje(),
        "tipo": "fixa", "responsabilidade": "pessoal",
    }  # fmt: skip
    assert cliente_ana.post("/recorrencias/nova/", dados).status_code == 302
    assert (Compra.objects.get().valor_total, Despesa.objects.count()) == (4_000, 0)
    assert "cartão Nubank" in cliente_ana.get("/recorrencias/").content.decode()


def test_comprovantes_de_compra_pagamento_e_antecipacao(cliente_ana, ana):
    c = nova_compra(ana, 30_000, 3)
    fatura = c.parcelas.first().fatura
    pago = pagar_fatura(ana, fatura, 100)
    antecipada = antecipacao.confirmar(
        ana, c.pk, chave=uuid4(), numeros=[3], valor=9_000, consultado_em=hoje(),
        data=hoje(), forma="pix", ip="127.0.0.1",
    )  # fmt: skip
    alvos = {
        f"compra:{c.pk}": f"/cartoes/compras/{c.pk}/",
        f"pagamento_fatura:{pago.pk}": f"/cartoes/faturas/{fatura.pk}/",
        f"antecipacao:{antecipada.pk}": f"/cartoes/compras/{c.pk}/",
    }
    for n, (alvo, pagina) in enumerate(alvos.items()):
        arquivo = SimpleUploadedFile(f"recibo{n}.pdf", b"%PDF-1.7 ficticio " + str(n).encode())
        r = cliente_ana.post("/comprovantes/enviar/", {"alvo": alvo, "arquivo": arquivo})
        assert r.url == pagina
        assert f"recibo{n}.pdf" in cliente_ana.get(pagina).content.decode()


def test_assinatura_no_cartao_muda_de_valor_e_encerra(cliente_ana, ana, monkeypatch):
    dados = {
        "chave": uuid4(), "descricao": "Streaming", "valor": "40", "frequencia": "mensal",
        "categoria": categoria(ana).pk, "forma": f"cartao:{cartao(ana).pk}", "primeira": hoje(),
        "tipo": "fixa", "responsabilidade": "pessoal",
    }  # fmt: skip
    cliente_ana.post("/recorrencias/nova/", dados)
    r = Recorrencia.objects.get()
    recorrencias.alterar_valor(ana, r.pk, 5_000, "127.0.0.1")
    futuro = hoje() + timedelta(days=32)
    monkeypatch.setattr("apps.recorrencias.servicos.hoje", lambda: futuro)
    recorrencias.gerar_pendentes(ana)
    valores = Compra.objects.order_by("data").values_list("valor_total", flat=True)
    assert list(valores) == [4_000, 5_000]
    recorrencias.encerrar(ana, r.pk, "127.0.0.1")
    futuro += timedelta(days=62)
    recorrencias.gerar_pendentes(ana)
    assert Compra.objects.count() == 2
