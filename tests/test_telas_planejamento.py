"""Telas de planejamento pelo cliente HTTP, e alertas."""

import re
from datetime import date, timedelta
from uuid import uuid4

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.alertas.consultas import Tipo, alertas
from apps.caixa.models import Movimento
from apps.despesas.models import Despesa
from apps.familia.models import Divisao
from apps.orcamento.models import OrcamentoVersao
from apps.planejamento import servicos
from tests.apoio import (
    categoria,
    dividir,
    nova_compra,
    nova_despesa,
    nova_receita,
    orcar,
    pagar,
    pessoa,
    reembolsar,
    saldo,
)  # fmt: skip

pytestmark = pytest.mark.django_db
DIA = date(2026, 12, 23)


@pytest.fixture(autouse=True)
def data_fixa(relogio):
    relogio(DIA)


def avisos(usuario):
    return {a.tipo.value: a.texto for a in alertas(usuario, servicos.atualizar(usuario))}


def test_familia_pelas_telas(cliente_ana, ana):
    assert "Cadastre antes" in cliente_ana.get("/familia/paga-por-outra-pessoa/").content.decode()
    cliente_ana.post("/familia/pessoas/nova/", {"chave": uuid4(), "nome": "João"})
    r = cliente_ana.post("/familia/pessoas/nova/", {"chave": uuid4(), "nome": "joão"})
    assert "nome" in r.context["form"].errors
    conta = nova_despesa(ana, 20_000)
    parte = {"chave": uuid4(), "pessoa": pessoa(ana).pk, "valor": "80"}
    assert cliente_ana.post(f"/familia/despesas/{conta.pk}/dividir/", parte).status_code == 302
    divisao = Divisao.objects.get()
    recebido = {"chave": uuid4(), "valor": "80", "data": DIA, "forma": "pix"}
    for _ in range(2):  # o mesmo envio repetido
        cliente_ana.post(f"/familia/divisoes/{divisao.pk}/receber/", recebido)
    assert (saldo(ana), Movimento.objects.count()) == (58_000, 1)
    pagina = cliente_ana.get("/familia/")
    assert (pagina.context["total_a_receber"], len(pagina.context["recebidos"])) == (0, 1)
    cliente_ana.post(f"/familia/reembolsos/{divisao.reembolsos.get().pk}/estornar/")
    assert cliente_ana.get("/familia/").context["total_a_receber"] == 8_000


def test_comprovante_do_reembolso_pela_tela(cliente_ana, ana):
    reembolso = reembolsar(ana, dividir(ana, nova_despesa(ana, 20_000), 8_000), 8_000)
    url = f"/familia/divisoes/{reembolso.divisao_id}/"
    opcoes = re.findall(r'<option value="([^"]+)"', cliente_ana.get(url).content.decode())
    assert opcoes == [f"reembolso:{reembolso.pk}"]
    arquivo = SimpleUploadedFile("pix.pdf", b"%PDF-x")
    r = cliente_ana.post("/comprovantes/enviar/", {"alvo": opcoes[0], "arquivo": arquivo})
    assert r.url == url
    assert "pix.pdf" in cliente_ana.get(url).content.decode()


def test_total_minha_parte_e_dos_outros(cliente_ana, ana):
    conta, compra = nova_despesa(ana, 20_000), nova_compra(ana, 20_000)
    for registro, url in ((conta, "/despesas/"), (compra, "/cartoes/compras/")):
        dividir(ana, registro, 8_000)
        c = cliente_ana.get(f"{url}{registro.pk}/").context
        assert (c["total_da_conta"], c["dos_outros"], c["minha_parte"]) == (20_000, 8_000, 12_000)


def test_conta_paga_por_outra_pessoa_pela_tela(cliente_ana, ana):
    dados = {
        "chave": uuid4(), "descricao": "Pizza", "pessoa": pessoa(ana).pk, "total": "100",
        "previsto": "40", "categoria": categoria(ana).pk, "vencimento": DIA, "forma": "pix",
    }  # fmt: skip
    r = cliente_ana.post("/familia/paga-por-outra-pessoa/", dados | {"previsto": "101"})
    assert "previsto" in r.context["form"].errors
    for _ in range(2):
        cliente_ana.post("/familia/paga-por-outra-pessoa/", dados)
    assert (Despesa.objects.get().previsto, saldo(ana)) == (4_000, 50_000)
    assert cliente_ana.get("/familia/").context["total_devo"] == 4_000


def test_orcamento_pelas_telas(cliente_ana, ana):
    lazer = categoria(ana, nome="Lazer")
    url = f"/orcamento/{lazer.pk}/"
    dados = {"chave": uuid4(), "valor": "100", "mes": "2026-12-01"}
    assert cliente_ana.post(url, dados | {"mes": "2026-11-01"}).status_code == 200
    assert cliente_ana.post(url, dados).status_code == 302
    nova_despesa(ana, 18_000, DIA, categoria=lazer)
    pagina = cliente_ana.get("/orcamento/")
    assert pagina.context["excesso"] == 8_000
    assert "R$ 80,00 acima do limite" in pagina.content.decode()
    assert "nenhuma categoria não essencial" in cliente_ana.get(f"{url}remanejar/").content.decode()
    cliente_ana.post(url, dados | {"valor": "", "mes": "2027-01-01"})
    assert cliente_ana.get("/orcamento/?mes=2027-01").context["itens"] == []
    receita = categoria(ana, "receita")
    assert cliente_ana.get(f"/orcamento/{receita.pk}/").status_code == 404


def test_planejamento_pelas_telas(cliente_ana, ana):
    nova_despesa(ana, 62_000, DIA)
    orcar(ana, "Lazer", 5_000)
    antes = [list(m.objects.values()) for m in (Despesa, OrcamentoVersao)]
    pagina = cliente_ana.get("/planejamento/").content.decode()
    assert "Faltam R$ 120,00 para fechar" in pagina
    assert "Nenhuma conta foi adiada" in pagina
    for url in ("/planejamento/mes/?mes=2027-02", "/planejamento/guardar/", "/alertas/", "/"):
        assert cliente_ana.get(url).status_code == 200
    assert [list(m.objects.values()) for m in (Despesa, OrcamentoVersao)] == antes


def test_sem_saldo_informado_as_telas_nao_quebram(cliente_ana, ana):
    ana.configuracao_set.all().delete()
    for url in (
        "/planejamento/", "/planejamento/mes/", "/planejamento/guardar/", "/orcamento/",
        f"/orcamento/{categoria(ana).pk}/", "/familia/", "/alertas/",
        "/planejamento/guardar/religar/",
    ):  # fmt: skip
        assert cliente_ana.get(url).status_code in (200, 302), url


def test_alertas_de_vencimento_e_dia_sem_expediente(ana):
    nova_despesa(ana, 1_000, DIA + timedelta(days=2), descricao="Água")  # Natal
    nova_despesa(ana, 1_000, DIA + timedelta(days=8), descricao="Longe")
    nova_despesa(ana, 1_000, DIA - timedelta(days=1), descricao="Velha")
    achados = avisos(ana)
    assert "vence em 2 dias, 25/12 (feriado nacional" in achados["conta"]
    assert "Água" in achados["conta"]
    assert "Velha venceu em 22/12" in achados["conta_vencida"]


def test_alertas_de_orcamento_cartao_reembolso_e_economia(ana):
    orcar(ana, "Lazer", 10_000)
    conta = nova_despesa(ana, 8_000, DIA, categoria=categoria(ana, nome="Lazer"))
    assert "80% do orçamento usado" in avisos(ana)["orcamento_perto"]
    pagar(ana, conta, 7_000, quitar=True)
    assert "R$ 10,00 a menos" in avisos(ana)["economia"]
    dividir(ana, nova_compra(ana, 75_000, 10), 5_000)
    achados = avisos(ana)
    assert "em 10 vezes" in achados["parcelada_alta"]
    assert "ainda deve R$ 50,00" in achados["reembolso"]
    assert {"parcelas", "antecipar"} <= set(achados)
    nova_despesa(ana, 90_000, DIA)
    achados = avisos(ana)
    assert "saldo" in achados
    assert "antecipar" not in achados


def test_desligar_e_antecedencia(cliente_ana, ana):
    nova_despesa(ana, 90_000, DIA + timedelta(days=5))
    assert {"saldo", "conta"} <= set(avisos(ana))
    dados = {
        "chave": uuid4(),
        "antecedencia": 3,
        "percentual_orcamento": 90,
        "percentual_renda": 10,
    }
    dados |= {t.value: "on" for t in Tipo if t != Tipo.SALDO}
    assert cliente_ana.post("/alertas/configurar/", dados).status_code == 302
    assert avisos(ana) == {}
    r = cliente_ana.post("/alertas/configurar/", dados | {"percentual_orcamento": 0})
    assert r.status_code == 200


def test_receita_prevista_nunca_entra_no_livre(ana):
    nova_receita(ana, 100_000, DIA + timedelta(days=5))
    assert servicos.atualizar(ana)["livre"].total == 50_000


def test_listas_mantem_ordem_por_data(ana):
    """Regressão: a soma dos pagamentos descartava a ordem padrão da consulta."""
    from apps.receitas.models import Receita

    for modelo in (Despesa, Receita):
        assert modelo.objects.do_usuario(ana).com_total().query.order_by
