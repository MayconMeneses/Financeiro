"""Cenários obrigatórios 1, 2 e 7 e regras de correção."""

from datetime import timedelta
from uuid import uuid4

import pytest

from apps.auditoria.models import Evento
from apps.caixa.models import Movimento
from apps.caixa.servicos import OperacaoInvalida, OperacaoRepetida, configurar
from apps.despesas import servicos as despesas
from apps.nucleo.tempo import hoje
from apps.painel.resumo import resumir
from apps.receitas import servicos as receitas
from apps.receitas.models import Receita
from tests.apoio import IP, atual, nova_despesa, nova_receita, pagar, receber, saldo

pytestmark = pytest.mark.django_db


def test_cenarios_1_e_2(ana):
    assert saldo(ana) == 50_000
    receita = nova_receita(ana, 250_000)
    assert saldo(ana) == 50_000, "previsão não aumenta o saldo"
    receber(ana, receita, 250_000)
    assert saldo(ana) == 300_000
    pagar(ana, nova_despesa(ana, 20_000), 20_000)
    assert saldo(ana) == 280_000


def test_cenario_7_pagamento_parcial(ana):
    despesa = nova_despesa(ana, 20_000)
    pagar(ana, despesa, 12_000)
    d = atual(ana, despesa)
    assert (d.restante, d.situacao, d.economia) == (8_000, "parcial", 0)
    pagar(ana, despesa, 8_000)
    d = atual(ana, despesa)
    assert (d.restante, d.situacao) == (0, "paga")
    with pytest.raises(OperacaoInvalida, match="já está paga"):
        pagar(ana, despesa, 1)
    assert saldo(ana) == 30_000


def test_quitada_por_menos_gera_economia_e_estorno_desfaz(ana):
    despesa = nova_despesa(ana, 20_000)
    pagamento = pagar(ana, despesa, 17_500, quitar=True)
    d = atual(ana, despesa)
    assert (d.situacao, d.economia, d.restante) == ("paga", 2_500, 0)
    despesas.estornar_pagamento(ana, pagamento.pk, IP)
    d = atual(ana, despesa)
    assert (d.situacao, d.economia, d.restante) == ("pendente", 0, 20_000)
    assert saldo(ana) == 50_000


def test_conta_mais_cara_mostra_excesso(ana):
    despesa = nova_despesa(ana, 20_000)
    pagar(ana, despesa, 23_000)
    d = atual(ana, despesa)
    assert (d.situacao, d.excesso, d.restante) == ("paga", 3_000, 0)


def test_estorno_preserva_historico_e_nao_repete(ana):
    pagamento = pagar(ana, nova_despesa(ana), 20_000, data=hoje() - timedelta(days=5))
    despesas.estornar_pagamento(ana, pagamento.pk, IP)
    with pytest.raises(OperacaoInvalida, match="já foi estornado"):
        despesas.estornar_pagamento(ana, pagamento.pk, IP)
    movimentos = list(Movimento.objects.order_by("id").values_list("tipo", "valor", "data"))
    dia = hoje() - timedelta(days=5)
    assert movimentos == [("pagamento", -20_000, dia), ("estorno", 20_000, dia)]


def test_cancelar_devolve_o_saldo_e_excluir_e_recusado(ana):
    despesa = nova_despesa(ana)
    pagar(ana, despesa, 12_000)
    with pytest.raises(OperacaoInvalida, match="tem histórico"):
        despesas.excluir(ana, despesa.pk, IP)
    despesas.cancelar(ana, despesa.pk, IP)
    assert atual(ana, despesa).situacao == "cancelada"
    assert saldo(ana) == 50_000
    with pytest.raises(OperacaoInvalida, match="cancelada"):
        pagar(ana, despesa, 100)


def test_editar_audita_so_o_que_mudou(ana):
    despesa = nova_despesa(ana)
    dados = {c: getattr(despesa, c) for c in despesas.CAMPOS}
    despesas.editar(ana, despesa.pk, dados, IP)
    assert not Evento.objects.filter(operacao="despesa.alterada").exists()
    despesas.editar(ana, despesa.pk, dados | {"previsto": 30_000}, IP)
    evento = Evento.objects.get(operacao="despesa.alterada")
    assert (evento.antes, evento.depois) == ({"previsto": 20_000}, {"previsto": 30_000})


def test_mesmo_formulario_nao_grava_duas_vezes(ana):
    despesa, chave = nova_despesa(ana), uuid4()
    pagar(ana, despesa, 5_000, chave=chave)
    with pytest.raises(OperacaoRepetida):
        pagar(ana, despesa, 5_000, chave=chave)
    assert saldo(ana) == 45_000


def test_falha_no_meio_nao_deixa_rastro(ana, monkeypatch):
    despesa, chave = nova_despesa(ana), uuid4()

    def falhar(*a, **k):
        raise RuntimeError("queda")

    with monkeypatch.context() as m:
        m.setattr("apps.despesas.servicos.registrar", falhar)
        with pytest.raises(RuntimeError):
            pagar(ana, despesa, 20_000, quitar=True, chave=chave)
    assert saldo(ana) == 50_000
    assert not Movimento.objects.exists()
    pagar(ana, despesa, 20_000, chave=chave)  # a mesma chave volta a valer


def test_receita_parcial_encerrada_e_estornada(ana):
    receita = nova_receita(ana, 100_000)
    primeiro = receber(ana, receita, 40_000)
    receber(ana, receita, 30_000, encerrar=True)
    r = Receita.objects.com_total().get()
    assert (r.situacao, r.realizado, r.restante) == ("recebida", 70_000, 0)
    receitas.estornar_recebimento(ana, primeiro.pk, IP)
    r = Receita.objects.com_total().get()
    assert (r.situacao, r.restante) == ("parcial", 70_000)
    assert saldo(ana) == 80_000
    receitas.cancelar(ana, receita.pk, IP)
    assert saldo(ana) == 50_000


def test_lancamento_antigo_nao_muda_o_saldo_inicial(ana):
    pagar(ana, nova_despesa(ana), 20_000, data=hoje() - timedelta(days=91))
    assert saldo(ana) == 50_000


def test_corrigir_saldo_inicial_recalcula(ana):
    pagar(ana, nova_despesa(ana), 20_000)
    dados = {
        "saldo_inicial": 100_000, "data_inicial": hoje(),
        "renda_referencia": 0, "meta_guardar": 0, "percentual_guardar": 50,
    }  # fmt: skip
    configurar(ana, dados, IP)
    assert saldo(ana) == 80_000
    mudanca = Evento.objects.filter(operacao="caixa.configurado").latest("id")
    assert mudanca.antes["saldo_inicial"] == 50_000


def test_painel_dinheiro_livre_e_estouro(ana):
    dia = hoje()
    nova_receita(ana, 250_000, data=dia + timedelta(days=10))
    nova_despesa(ana, 10_000, dia - timedelta(days=2))  # atrasada
    nova_despesa(ana, 15_000, dia + timedelta(days=10))  # no dia do recebimento, ainda conta
    nova_despesa(ana, 99_999, dia + timedelta(days=11))  # depois do recebimento
    r = resumir(ana)
    assert (r["livre"].atrasadas, r["livre"].a_vencer, r["livre"].total) == (10_000, 15_000, 25_000)
    assert r["por_recebimento"]
    assert not r["orientacao"].estourou
    nova_despesa(ana, 35_000, dia)
    r = resumir(ana)
    assert r["orientacao"].falta_para_fechar == 10_000
    assert r["orientacao"].falta_para_meta == 15_000


def test_renda_sugerida_ignora_extraordinaria_e_mes_atual(ana):
    assert receitas.renda_sugerida(ana) is None
    inicio = hoje().replace(day=1)
    for n, valor in enumerate((200_000, 260_000, 240_000), start=1):
        dia = (inicio - timedelta(days=1 + 31 * (n - 1))).replace(day=1)
        nova_receita(ana, valor, dia, recebida={"valor": valor, "data": dia, "forma": "pix"})
        nova_receita(
            ana, 900_000, dia, extraordinaria=True,
            recebida={"valor": 900_000, "data": dia, "forma": "pix"},
        )  # fmt: skip
    nova_receita(ana, 1, hoje(), recebida={"valor": 1, "data": hoje(), "forma": "pix"})
    assert receitas.totais_dos_ultimos_meses(ana) == [240_000, 260_000, 200_000]
    assert receitas.renda_sugerida(ana) == 233_333
