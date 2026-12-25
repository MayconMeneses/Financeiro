"""Formulários e rotas financeiras pelo caminho do navegador."""

from datetime import timedelta
from uuid import uuid4

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.auditoria.models import Evento
from apps.cartoes.servicos import antecipacao, faturas
from apps.categorias.models import Categoria
from apps.comprovantes.models import Comprovante
from apps.despesas.models import Despesa, Pagamento
from apps.importacao import servicos as importacao
from apps.nucleo.tempo import hoje
from apps.planejamento.models import AjusteGuardar
from apps.planejamento.servicos import atualizar as planejar
from apps.receitas.models import Receita
from tests.apoio import (
    categoria,
    destinar,
    dividir,
    investir,
    nova_compra,
    nova_despesa,
    nova_receita,
    objetivo,
    pagar,
    pagar_fatura,
    receber,
    reembolsar,
    saldo,
)  # fmt: skip
from tests.conftest import entrar
from tests.test_isolamento import rotas

SO_POST = {
    "contas:encerrar_acesso", "contas:cancelar_convite", "contas:bloquear", "contas:reativar",
    "importacao:categoria",
}  # fmt: skip
pytestmark = pytest.mark.django_db


def formulario(usuario, **troca):
    return {
        "chave": uuid4(), "descricao": "Mercado", "previsto": "1.234,56", "vencimento": hoje(),
        "categoria": categoria(usuario).pk, "forma": "pix", "tipo": "variavel",
        "responsabilidade": "pessoal",
    } | troca  # fmt: skip


def test_cadastra_despesa_e_repete_sem_duplicar(cliente_ana, ana):
    dados = formulario(ana, paga="on")
    assert cliente_ana.post("/despesas/nova/", dados).status_code == 302
    r = cliente_ana.post("/despesas/nova/", dados, follow=True)
    assert "Nada foi duplicado" in r.content.decode()
    assert Despesa.objects.get().previsto == 123_456
    assert saldo(ana) == 50_000 - 123_456


@pytest.mark.parametrize(
    ("troca", "campo"),
    [
        ({"previsto": "0"}, "previsto"),
        ({"previsto": "-5"}, "previsto"),
        ({"previsto": "abc"}, "previsto"),
        ({"descricao": ""}, "descricao"),
        ({"vencimento": "0001-01-01"}, "vencimento"),
        ({"forma": "credito"}, "forma"),
        ({"categoria": "999999"}, "categoria"),
        ({"chave": "x"}, "chave"),
    ],
)
def test_recusa_dados_invalidos(cliente_ana, ana, troca, campo):
    r = cliente_ana.post("/despesas/nova/", formulario(ana) | troca)
    assert r.context["form"].errors[campo]
    assert not Despesa.objects.exists()


def test_pagamento_futuro_e_recusado(cliente_ana, ana):
    amanha = hoje() + timedelta(days=1)
    r = cliente_ana.post("/despesas/nova/", formulario(ana, paga="on", vencimento=amanha))
    assert r.context["form"].errors["vencimento"]
    dados = {"chave": uuid4(), "valor": "10", "data": amanha, "forma": "pix", "quitar": "nao"}
    r = cliente_ana.post(f"/despesas/{nova_despesa(ana).pk}/pagar/", dados)
    assert r.context["form"].errors["data"]
    assert not Pagamento.objects.exists()


def test_pagou_menos_precisa_responder_o_que_acontece(cliente_ana, ana):
    url = f"/despesas/{nova_despesa(ana).pk}/pagar/"
    dados = {"valor": "175", "data": hoje(), "forma": "pix"}
    r = cliente_ana.post(url, dados | {"chave": uuid4()})
    assert r.context["form"].errors["quitar"]
    assert not Pagamento.objects.exists()
    cliente_ana.post(url, dados | {"chave": uuid4(), "valor": "200"})  # total não pergunta
    assert Pagamento.objects.count() == 1


def test_categoria_de_outra_pessoa_ou_de_receita_e_recusada(cliente_ana, ana, bruno):
    for alheia in (categoria(bruno), categoria(ana, "receita")):
        r = cliente_ana.post("/despesas/nova/", formulario(ana, categoria=alheia.pk))
        assert r.context["form"].errors["categoria"]


def test_todas_as_rotas_negam_registros_de_outra_pessoa(cliente_ana, ana, bruno):
    """Bruno tem um registro de cada tipo. Ana não vê, não altera e não descobre que existem."""
    planejar(bruno)
    pagamento = pagar(bruno, nova_despesa(bruno), 100)
    recebimento = receber(bruno, nova_receita(bruno), 100)
    cliente_bruno, _ = entrar(email="bruno@exemplo.test")
    arquivo = SimpleUploadedFile("a.pdf", b"%PDF-x")
    cliente_bruno.post(
        "/comprovantes/enviar/", {"alvo": f"despesa:{pagamento.despesa_id}", "arquivo": arquivo}
    )
    cliente_bruno.post(
        "/recorrencias/nova/",
        {
            "chave": uuid4(), "descricao": "X", "valor": "1", "categoria": categoria(bruno).pk,
            "forma": "pix", "frequencia": "mensal", "primeira": hoje(), "tipo": "fixa",
            "responsabilidade": "pessoal",
        },
    )  # fmt: skip
    compra = nova_compra(bruno, 30_000, 3)
    fatura = compra.parcelas.first().fatura
    pago = pagar_fatura(bruno, fatura, 100)
    ajuste = faturas.ajustar(
        bruno, fatura.pk, chave=uuid4(), tipo="encargo", valor=5, descricao="", ip="127.0.0.1"
    )
    antecipada = antecipacao.confirmar(
        bruno, compra.pk, chave=uuid4(), numeros=[3], valor=9_000, consultado_em=hoje(),
        data=hoje(), forma="pix", ip="127.0.0.1",
    )  # fmt: skip
    divisao = dividir(bruno, Despesa.objects.get(pk=pagamento.despesa_id), 1_000)
    reembolso = reembolsar(bruno, divisao, 400)
    objetivo_dele = objetivo(bruno)
    separado = investir(bruno, 100, existia=True)
    economia = nova_despesa(bruno, 20_000)
    pagar(bruno, economia, 17_500, quitar=True)
    destino = destinar(bruno, economia, 2_500, "livre")
    ajuste_guardar = AjusteGuardar.objects.get()
    lote, _ = importacao.receber(bruno, "a.csv", b"Data;Valor\n01/01/2026;1,00", None, "127.0.0.1")
    ids = {
        "relatorios": 1, "copias": 1, "importacao": lote.pk,
        "reservas": objetivo_dele.pk, "investimentos": separado.pk,
        "investimentos:estornar": separado.ultimo.pk, "sobras": destino.pk,
        "sobras:destinar": economia.pk,
        "familia": divisao.pk, "familia:pessoa_editar": divisao.pessoa_id,
        "familia:dividir_despesa": pagamento.despesa_id, "familia:dividir_compra": compra.pk,
        "familia:reembolso_estornar": reembolso.pk, "orcamento": categoria(bruno).pk,
        "planejamento:desfazer": ajuste_guardar.pk,
        "despesas": pagamento.despesa_id, "receitas": recebimento.receita_id,
        "despesas:estornar": pagamento.pk, "receitas:estornar": recebimento.pk,
        "comprovantes": Comprovante.objects.get().pk, "categorias": categoria(bruno).pk,
        "recorrencias": bruno.recorrencia_set.get().pk,
        "contas": bruno.sessao_set.get().pk,
        "contas:bloquear": ana.pk, "contas:reativar": ana.pk,
        "central:ativar": ana.pk,  # sem a ligação, a rota não existe
        "cartoes:cartao": compra.cartao_id, "cartoes:cartao_editar": compra.cartao_id,
        "cartoes:fatura": fatura.pk, "cartoes:fatura_pagar": fatura.pk,
        "cartoes:fatura_ajustar": fatura.pk, "cartoes:pagamento_estornar": pago.pk,
        "cartoes:ajuste_remover": ajuste.pk, "cartoes:antecipacao_desfazer": antecipada.pk,
    } | {
        f"cartoes:compra{acao}": compra.pk
        for acao in ("", "_editar", "_cancelar", "_estornar", "_antecipar")
    }  # fmt: skip
    minha, minha_compra = nova_despesa(ana), nova_compra(ana, 1_000)
    antes = (saldo(bruno), Evento.objects.count(), Despesa.objects.count())
    conferidas = 0
    for nome, url in rotas():
        if "/1/" not in url:
            continue
        pk = ids.get(nome) or ids[nome.split(":")[0]]
        url = url.replace("/1/", f"/{pk}/")
        metodos = ("post",) if nome in SO_POST else ("get", "post")
        for metodo in metodos:
            status = getattr(cliente_ana, metodo)(url, {"chave": uuid4()}).status_code
            # Rotas só de leitura recusam POST antes de procurar o registro.
            assert status == 404 or (metodo == "post" and status == 405), (nome, metodo, status)
        conferidas += 1
    assert conferidas >= 66
    for alvo, pk in (
        ("despesa", pagamento.despesa_id), ("compra", compra.pk), ("pagamento_fatura", pago.pk),
        ("antecipacao", antecipada.pk), ("reembolso", reembolso.pk),
    ):  # fmt: skip
        dados = {"alvo": f"{alvo}:{pk}", "arquivo": arquivo}
        assert cliente_ana.post("/comprovantes/enviar/", dados).status_code == 404
    parte = {"chave": uuid4(), "pessoa": divisao.pessoa_id, "valor": "1"}
    for url in (
        f"/familia/despesas/{minha.pk}/dividir/",
        f"/familia/compras/{minha_compra.pk}/dividir/",
    ):
        assert "pessoa" in cliente_ana.post(url, parte).context["form"].errors
    alheia = parte | {
        "descricao": "X", "total": "2", "previsto": "1", "vencimento": hoje(),
        "categoria": categoria(bruno).pk,
    }  # fmt: skip
    erros = cliente_ana.post("/familia/paga-por-outra-pessoa/", alheia).context["form"].errors
    assert {"pessoa", "categoria"} <= set(erros)
    assert (saldo(bruno), Evento.objects.count(), Despesa.objects.count()) == antes
    r = cliente_ana.get(f"/despesas/nova/?duplicar={pagamento.despesa_id}")
    assert r.status_code == 404


def test_filtros_e_busca(cliente_ana, ana):
    nova_despesa(ana, descricao="Aluguel", vencimento=hoje() - timedelta(days=400))
    paga = nova_despesa(ana, descricao="Mercado")
    pagar(ana, paga, 20_000)
    nova_despesa(ana, descricao="Farmácia")

    def achados(consulta):
        return [i.descricao for i in cliente_ana.get(f"/despesas/{consulta}").context["itens"]]

    assert achados("") == ["Mercado", "Farmácia"]
    assert achados("?q=alug") == ["Aluguel"]
    assert achados("?situacao=paga") == ["Mercado"]
    assert achados("?q=%25") == []
    for estranho in ("?mes=2026-13", "?categoria=abc", "?q=%00", "?mes=' OR 1=1", "?duplicar=x"):
        assert cliente_ana.get(f"/despesas/{estranho}").status_code == 200


def test_sugestao_usa_a_ultima_despesa_igual(cliente_ana, ana, bruno):
    nova_despesa(bruno, descricao="Padaria")
    assert cliente_ana.get("/despesas/sugestao/?descricao=padaria").json() == {}
    d = nova_despesa(ana, descricao="Padaria", forma="debito")
    r = cliente_ana.get("/despesas/sugestao/?descricao=PADARIA").json()
    assert r == {"categoria": d.categoria_id, "forma": "debito"}


def test_categoria_repetida_e_arquivada(cliente_ana, ana):
    r = cliente_ana.post("/categorias/", {"nome": "lazer", "natureza": "despesa"})
    assert "Já existe" in r.content.decode()
    lazer = Categoria.objects.get(usuario=ana, nome="Lazer")
    cliente_ana.post(f"/categorias/{lazer.pk}/", {"nome": "Lazer", "arquivada": "on"})
    assert "Lazer</option>" not in cliente_ana.get("/despesas/nova/").content.decode()
    cliente_ana.post("/categorias/", {"nome": "Cinema", "natureza": "despesa", "pai": ""})
    assert Evento.objects.filter(operacao__startswith="categoria.").count() == 2


def test_recebimento_pela_tela(cliente_ana, ana):
    dados = {
        "chave": uuid4(), "descricao": "Bico", "previsto": "300", "data_prevista": hoje(),
        "categoria": categoria(ana, "receita").pk, "recebida": "on",
    }  # fmt: skip
    cliente_ana.post("/receitas/nova/", dados)
    receita = Receita.objects.get()
    assert saldo(ana) == 80_000
    url = f"/receitas/recebimentos/{receita.recebimentos.get().pk}/estornar/"
    assert "volta a ficar previsto" in cliente_ana.get(url).content.decode()
    assert saldo(ana) == 80_000, "abrir a confirmação não altera nada"
    cliente_ana.post(url)
    assert saldo(ana) == 50_000


def test_estouro_aparece_em_texto_e_cor(cliente_ana, ana):
    nova_despesa(ana, 60_000)
    pagina = cliente_ana.get("/").content.decode()
    assert "estourou" in pagina
    assert "R$ 100,00 acima do limite" in pagina
    assert "R$ 150,00" in pagina


@pytest.mark.parametrize(("dias", "avisa"), [(91, True), (90, False)])
def test_lancamento_anterior_ao_saldo_inicial_avisa(cliente_ana, ana, dias, avisa):
    """O saldo inicial da fixture foi informado há 90 dias."""
    dia = hoje() - timedelta(days=dias)
    despesa = formulario(ana, paga="on", vencimento=dia)
    receita = {
        "chave": uuid4(), "descricao": "Bico", "previsto": "300", "data_prevista": dia,
        "categoria": categoria(ana, "receita").pk, "recebida": "on",
    }  # fmt: skip
    baixa = {"valor": "200", "data": dia, "forma": "pix"}
    envios = [
        ("/despesas/nova/", despesa),
        ("/receitas/nova/", receita),
        (f"/despesas/{nova_despesa(ana).pk}/pagar/", baixa | {"chave": uuid4()}),
        (f"/receitas/{nova_receita(ana, 20_000).pk}/receber/", baixa | {"chave": uuid4()}),
    ]
    for url, dados in envios:
        antes = saldo(ana)
        r = cliente_ana.post(url, dados, follow=True)
        assert ("Este lançamento é anterior a" in r.content.decode()) is avisa, url
        assert (saldo(ana) == antes) is avisa, url


def test_salvar_filha_de_categoria_arquivada_mantem_a_mae(cliente_ana, ana):
    mae = Categoria.objects.get(usuario=ana, nome="Lazer")
    filha = Categoria.objects.create(usuario=ana, nome="Cinema", natureza="despesa", pai=mae)
    Categoria.objects.filter(pk=mae.pk).update(arquivada=True)
    pagina = cliente_ana.get(f"/categorias/{filha.pk}/").content.decode()
    assert f'<option value="{mae.pk}" selected>' in pagina
    cliente_ana.post(f"/categorias/{filha.pk}/", {"nome": "Cinema", "pai": mae.pk})
    filha.refresh_from_db()
    assert filha.pai == mae
