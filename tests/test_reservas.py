"""Dinheiro virtual, separado, sobras (cenário 9) e o plano de guardar."""

from datetime import date

import pytest

from apps.caixa.models import Movimento
from apps.caixa.servicos import OperacaoInvalida
from apps.investimentos import servicos as investimentos
from apps.investimentos.models import Investimento
from apps.painel.resumo import resumir
from apps.planejamento.servicos import atualizar
from apps.reservas import consultas, servicos
from apps.reservas.models import Alocacao
from tests.apoio import (
    IP,
    categoria,
    estornar_unico,
    evento,
    guardar,
    investir,
    nova_compra,
    nova_despesa,
    nova_receita,
    objetivo,
    orcar,
    pagar,
    reserva,
    retirar,
    saldo,
)  # fmt: skip
from tests.conftest import criar_usuario

pytestmark = pytest.mark.django_db
DIA = date(2026, 12, 23)


@pytest.fixture(autouse=True)
def em_dezembro(relogio):
    relogio(DIA)


def numeros(usuario):
    r = atualizar(usuario)
    return r["livre"].total, r["plano"].valor, r["para_gastar"]


def test_regra_a_completa(db):
    ana = criar_usuario("Ana", 300_000)
    guardar(ana, reserva(ana), 50_000)
    guardar(ana, objetivo(ana), 20_000)
    nova_receita(ana, data=date(2026, 12, 28))
    nova_despesa(ana, 35_000, DIA, categoria=categoria(ana, nome="Moradia"))
    nova_compra(ana, 45_000, categoria=categoria(ana, nome="Lazer"))
    orcar(ana, "Alimentação", 60_000)
    comida = nova_despesa(ana, 20_000, DIA, categoria=categoria(ana, nome="Alimentação"))
    pagar(ana, comida, 20_000)
    livre = resumir(ana)["livre"]
    assert (livre.saldo, livre.reservado, livre.total) == (280_000, 70_000, 90_000)


def test_guardar_nao_desconta_duas_vezes(ana):
    assert numeros(ana) == (50_000, 25_000, 25_000)
    guardar(ana, reserva(ana), 10_000)
    assert numeros(ana) == (40_000, 25_000, 25_000)
    guardar(ana, reserva(ana), 15_000)
    assert numeros(ana) == (25_000, 25_000, 25_000)
    assert atualizar(ana)["orientacao"].falta_para_meta == 0
    assert saldo(ana) == 50_000


def test_retirar_de_reserva_antiga_libera_tudo(ana, relogio):
    guardar(ana, reserva(ana), 20_000)
    relogio(date(2027, 1, 5))
    antes = numeros(ana)
    assert antes == (30_000, 15_000, 15_000)
    retirar(ana, reserva(ana), 20_000)
    assert numeros(ana) == (50_000, 15_000, 35_000)
    pagar(ana, nova_despesa(ana, 20_000), 20_000)
    assert numeros(ana) == antes


def test_limites_do_virtual(ana):
    r = reserva(ana)
    with pytest.raises(OperacaoInvalida, match=r"sobra depois das contas é de R\$ 500,00"):
        guardar(ana, r, 50_001)
    guardar(ana, r, 5_000)
    with pytest.raises(OperacaoInvalida, match="só R"):
        retirar(ana, r, 5_001)
    nova_despesa(ana, 60_000, DIA)
    with pytest.raises(OperacaoInvalida, match="Não há sobra"):
        guardar(ana, r, 1)
    # Falta dinheiro, e mesmo assim nada sai da reserva sozinho.
    atualizar(ana)
    assert consultas.reservado(ana) == 5_000


def test_virtual_vira_separado_sem_mudar_a_sobra(ana):
    r = reserva(ana)
    guardar(ana, r, 20_000)
    antes = numeros(ana)
    inv = investir(ana, 20_000, cofre=r, reservado=True)
    assert numeros(ana) == antes
    assert (saldo(ana), consultas.reservado(ana), consultas.fora_do_saldo(ana)) == (
        30_000, 0, 20_000,
    )  # fmt: skip
    evento(ana, inv, "resgate", 5_000, reservado=True)
    assert numeros(ana) == antes
    assert (saldo(ana), consultas.reservado(ana)) == (35_000, 5_000)
    estornar_unico(ana, inv)
    assert numeros(ana) == antes
    assert (saldo(ana), consultas.reservado(ana)) == (30_000, 0)


def test_separar_com_data_do_mes_passado_nao_distorce_o_plano(ana):
    r = reserva(ana)
    guardar(ana, r, 20_000)
    antes = numeros(ana)
    inv = investir(ana, 100, existia=True, cofre=r, data_do_evento=date(2026, 11, 1))
    evento(ana, inv, "aplicacao", 20_000, reservado=True, data=date(2026, 11, 20))
    assert numeros(ana) == antes


def test_aplicacao_direta_e_valor_que_ja_existia(ana):
    investir(ana, 90_000, existia=True)
    assert (saldo(ana), numeros(ana)) == (50_000, (50_000, 25_000, 25_000))
    investir(ana, 25_000, nome="CDB", tipo="renda_fixa")
    assert (saldo(ana), numeros(ana)) == (25_000, (25_000, 25_000, 25_000))
    r = resumir(ana)
    assert (r["pago_no_mes"], r["recebido_no_mes"]) == (0, 0)
    assert Movimento.objects.get().tipo == "aplicacao"


def test_aplicar_acima_da_sobra_exige_confirmar(ana):
    inv = investir(ana, 100, existia=True)
    with pytest.raises(investimentos.AcimaDaSobra):
        evento(ana, inv, "aplicacao", 50_001)
    evento(ana, inv, "aplicacao", 50_001, ciente=True)
    assert saldo(ana) == -1


def test_eventos_do_investimento(ana):
    inv = investir(ana, 10_000)
    evento(ana, inv, "rendimento", 100)
    evento(ana, inv, "atualizacao", 9_500)  # desvalorizou
    inv = Investimento.objects.get()
    assert (inv.saldo, inv.aplicado) == (9_500, 10_000)
    assert saldo(ana) == 40_000
    with pytest.raises(OperacaoInvalida, match="saldo informado"):
        evento(ana, inv, "resgate", 9_501)
    with pytest.raises(OperacaoInvalida, match="Siga a ordem"):
        evento(ana, inv, "resgate", 1, data=date(2026, 12, 22))
    with pytest.raises(OperacaoInvalida, match="Só o último"):
        investimentos.estornar(ana, inv.primeiro.pk, IP)
    with pytest.raises(OperacaoInvalida, match="antes"):
        investimentos.encerrar(ana, inv.pk, IP)
    evento(ana, inv, "resgate", 9_500)
    investimentos.encerrar(ana, inv.pk, IP)
    assert saldo(ana) == 49_500


def test_liquidez_so_conta_quando_informada(ana):
    r = reserva(ana, meta=100_000)
    guardar(ana, r, 1_000)
    investir(ana, 2_000, existia=True, cofre=r)
    investir(ana, 3_000, existia=True, cofre=r, liquidez="imediata")
    investir(ana, 4_000, existia=True, cofre=r, tipo="renda_fixa")
    g = consultas.guardados(ana)[0]
    assert (g.virtual, g.separado, g.investido, g.resgatavel) == (1_000, 5_000, 4_000, 3_000)
    assert (g.total, g.restante, g.percentual, g.ritmo) == (10_000, 90_000, 10, 1_000)


def test_meta_automatica_da_reserva(ana, relogio):
    ana.configuracao_set.update(data_inicial=date(2026, 9, 1))
    assert consultas.base_essencial(ana).mensal is None
    orcar(ana, "Alimentação", 60_000)
    reserva(ana, etapa=3)
    assert consultas.guardados(ana)[0].meta == 180_000
    casa = categoria(ana, nome="Moradia")
    for mes, valor in ((9, 10_000), (10, 20_000), (11, 30_000)):
        nova_despesa(ana, valor, date(2026, mes, 5), categoria=casa)
        nova_despesa(ana, 99_999, date(2026, mes, 5), categoria=categoria(ana, nome="Lazer"))
    assert consultas.base_essencial(ana).mensal == 20_000
    assert consultas.guardados(ana)[0].meta == 60_000


def test_objetivo_calcula_o_mes_e_a_previsao(ana):
    o = objetivo(ana, meta=60_000, prazo=date(2027, 2, 10))
    g = consultas.guardados(ana)[0]
    assert (g.por_mes, g.falta_no_mes, g.previsao) == (20_000, 20_000, None)
    guardar(ana, o, 20_000)
    g = consultas.guardados(ana)[0]
    assert (g.por_mes, g.falta_no_mes, g.restante) == (20_000, 0, 40_000)
    assert g.previsao == date(2027, 2, 1)


def test_arquivar_exige_objetivo_vazio(ana):
    o = objetivo(ana)
    guardar(ana, o, 1_000)
    with pytest.raises(OperacaoInvalida, match="Retire antes"):
        servicos.arquivar(ana, o.pk, IP)
    retirar(ana, o, 1_000)
    servicos.arquivar(ana, o.pk, IP)
    with pytest.raises(OperacaoInvalida, match="arquivado"):
        guardar(ana, o, 1)
    objetivo(ana)  # o nome volta a ficar livre


def test_sugestao_so_grava_aprovada(ana):
    reserva(ana, meta=10_000)
    objetivo(ana, meta=100_000)
    partes = servicos.sugerir(ana, atualizar(ana)["a_guardar"])
    assert [(str(g.cofre), v) for g, v in partes] == [("Reserva", 10_000), ("Celular", 15_000)]
    assert not Alocacao.objects.exists()
    visto = servicos.assinatura(partes)
    assert servicos.aplicar_sugestao(ana, visto=visto, ip=IP) == 25_000
    assert numeros(ana) == (25_000, 25_000, 25_000)
    with pytest.raises(OperacaoInvalida, match="números mudaram"):
        servicos.aplicar_sugestao(ana, visto=visto, ip=IP)


@pytest.mark.parametrize("caso", ["reservado", "aplicado", "separado"])
def test_informar_o_saldo_de_novo_nao_desconta_o_guardado_outra_vez(ana, relogio, caso):
    r = reserva(ana)
    if caso != "aplicado":
        guardar(ana, r, 25_000)
    if caso != "reservado":
        investir(ana, 25_000, cofre=r, reservado=caso == "separado")
    antes = numeros(ana)
    config, atual = ana.configuracao_set.get(), saldo(ana)
    relogio(date(2026, 12, 28))
    config.data_inicial, config.saldo_inicial = date(2026, 12, 28), atual
    config.save()
    assert numeros(ana) == antes == (25_000, 25_000, 25_000)


def test_mes_em_que_o_uso_comecou_nao_e_mes_completo(ana, relogio):
    ana.configuracao_set.update(data_inicial=DIA)
    orcar(ana, "Alimentação", 60_000)
    casa = categoria(ana, nome="Moradia")
    for mes, valor in ((date(2026, 12, 28), 900), (date(2027, 1, 5), 30_000),
                       (date(2027, 2, 5), 30_000), (date(2027, 3, 5), 30_000)):  # fmt: skip
        nova_despesa(ana, valor, mes, categoria=casa)
    relogio(date(2027, 3, 10))
    assert "orçamento" in consultas.base_essencial(ana).origem
    relogio(date(2027, 4, 10))
    assert consultas.base_essencial(ana).mensal == 30_000
