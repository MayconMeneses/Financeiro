"""Regressões: a fatura acompanha a correção da compra e nada digitado se perde."""

from datetime import date
from uuid import uuid4

import pytest

from apps.cartoes.models import Ajuste
from tests.apoio import cartao, nova_compra, pagar_fatura

pytestmark = pytest.mark.django_db
FEV = date(2027, 2, 1)


def editar(cliente, compra, **troca):
    url = f"/cartoes/compras/{compra.pk}/editar/"
    inicial = cliente.get(url).context["form"].initial
    dados = {c: v for c, v in inicial.items() if v not in (None, "")}
    dados |= {"valor_total": "300", "chave": uuid4()}
    dados |= {c: getattr(dados[c], "pk", dados[c]) for c in ("cartao", "categoria")} | troca
    r = cliente.post(url, dados)
    assert r.status_code == 302, r.context["form"].errors
    return compra.parcelas.get().fatura.vencimento


def test_corrigir_o_cartao_ou_a_data_leva_para_a_fatura_certa(cliente_ana, ana, relogio):
    relogio(date(2026, 12, 26))
    c = nova_compra(ana, onde=cartao(ana, "Inter"), data=date(2026, 12, 25))
    assert c.parcelas.get().fatura.vencimento == date(2027, 2, 1)
    assert editar(cliente_ana, c, data="2026-12-20") == date(2027, 1, 1)
    assert editar(cliente_ana, c, cartao=cartao(ana).pk) == date(2027, 1, 7)


def test_mudar_so_o_texto_de_compra_antiga_nao_muda_a_fatura(cliente_ana, ana, relogio):
    relogio(date(2026, 11, 5))
    c = nova_compra(ana)
    relogio(FEV.replace(day=20))
    assert editar(cliente_ana, c, descricao="Feira") == date(2026, 12, 7)


def test_fatura_escolhida_a_mao_e_preservada(cliente_ana, ana, relogio):
    relogio(date(2026, 12, 26))
    c = nova_compra(ana, primeira=FEV)
    assert editar(cliente_ana, c, data="2026-12-24") == date(2027, 2, 7)


def test_ajuste_recusado_mantem_o_que_foi_digitado(cliente_ana, ana, relogio):
    relogio(date(2026, 12, 23))
    fatura = nova_compra(ana).parcelas.get().fatura
    pagar_fatura(ana, fatura, 30_000)
    relogio(date(2027, 1, 3))
    dados = {"chave": uuid4(), "tipo": "encargo", "valor": "10", "descricao": "Juros"}
    r = cliente_ana.post(f"/cartoes/faturas/{fatura.pk}/incluir/", dados)
    assert r.context["form"].errors["valor"]
    assert 'value="Juros"' in r.content.decode()
    assert not Ajuste.objects.exists()
