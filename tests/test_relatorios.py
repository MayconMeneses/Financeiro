"""Os relatórios mostram os mesmos valores das telas e do domínio."""

from datetime import date
from uuid import uuid4

import pytest

from apps.cartoes.consultas import extratos, parcelamentos
from apps.cartoes.models import Compra
from apps.cartoes.servicos import antecipacao, compras
from apps.cartoes.servicos.faturas import preparar
from apps.despesas import servicos as despesas
from apps.despesas.models import Pagamento
from apps.dominio.datas import somar_meses
from apps.orcamento.consultas import quadro, total_gasto
from apps.painel.resumo import resumir
from apps.planejamento.consultas import fluxo
from apps.receitas import servicos as receitas
from apps.relatorios.catalogo import RELATORIOS
from apps.reservas.consultas import guardados
from tests.apoio import (
    IP,
    cartao,
    categoria,
    dividir,
    guardar,
    investir,
    nova_compra,
    nova_despesa,
    nova_receita,
    objetivo,
    obrigacao,
    orcar,
    pagar,
    pagar_fatura,
    receber,
    reembolsar,
    reserva,
    saldo,
)

pytestmark = pytest.mark.django_db
MES = date(2026, 12, 1)


def relatorio(usuario, nome, **filtros):
    inicio = MES if RELATORIOS[nome].futuro else somar_meses(MES, -5)
    fim = somar_meses(MES, 11) if RELATORIOS[nome].futuro else MES
    return RELATORIOS[nome].montar(usuario, {"de": inicio, "ate": fim} | filtros)


@pytest.fixture
def cenario(ana, relogio):
    """Um pouco de tudo: parcial, estorno, cancelamento, parcelas, antecipação e divisão."""
    mercado = categoria(ana, nome="Alimentação")
    casa = categoria(ana, nome="Moradia")
    orcar(ana, "Alimentação", 30_000)
    parcial = nova_despesa(ana, 20_000, date(2026, 12, 28), categoria=mercado)
    pagar(ana, parcial, 5_000)
    menor = nova_despesa(ana, 20_000, date(2026, 12, 20), descricao="Luz", categoria=casa)
    pagar(ana, menor, 17_500, quitar=True)
    errada = pagar(ana, nova_despesa(ana, 9_000, date(2026, 12, 5), categoria=casa), 9_000)
    despesas.estornar_pagamento(ana, errada.pk, IP)
    cancelada = nova_despesa(ana, 7_000, date(2026, 12, 6), descricao="Cancelada")
    despesas.cancelar(ana, cancelada.pk, IP)
    relogio(date(2026, 11, 10))
    parcelada = nova_compra(ana, 60_000, 6, categoria=mercado)
    relogio(date(2026, 12, 23))
    antecipacao.confirmar(
        ana, parcelada.pk, chave=uuid4(), numeros=[6], valor=9_000,
        consultado_em=date(2026, 12, 23), data=date(2026, 12, 23), forma="pix", ip=IP,
    )  # fmt: skip
    jantar = nova_despesa(ana, 12_000, date(2026, 12, 23), descricao="Jantar", categoria=mercado)
    pagar(ana, jantar, 12_000)
    reembolsar(ana, dividir(ana, jantar, 6_000), 2_000)
    receber(ana, nova_receita(ana, 100_000, date(2026, 12, 10)), 60_000)
    trocada = receber(ana, nova_receita(ana, 5_000, date(2026, 11, 10)), 5_000)
    receitas.estornar_recebimento(ana, trocada.pk, IP)
    nova_receita(ana, 80_000, date(2026, 12, 30))
    guardar(ana, reserva(ana), 3_000)
    investir(ana, 4_000, cofre=objetivo(ana))
    preparar(ana)
    return ana


def test_despesas_batem_com_o_orcamento_do_mes(cenario):
    itens = quadro(cenario, MES)
    do_mes = relatorio(cenario, "despesas", de=MES)
    assert do_mes.totais[-1].valores[-1] == total_gasto(itens)
    # 20.000 + 17.500 + 9.000 (voltou a pendente) + parcela 10.000 + metade do jantar 6.000
    assert total_gasto(itens) == 62_500
    assert "Cancelada" not in [i.valores[1] for i in do_mes.linhas]
    por_categoria = {i.valores[0]: i.valores[1:] for i in relatorio(
        cenario, "categorias", de=MES).linhas}  # fmt: skip
    assert por_categoria == {
        str(i.categoria): (i.linha.gasto.usado, i.linha.orcado, i.linha.excesso or None)
        for i in itens
    }
    alimentacao = next(i for i in relatorio(cenario, "categorias", de=MES).linhas if i.alerta)
    assert alimentacao.alerta == "R$ 60,00 acima do limite"


def test_linhas_somam_o_total_em_todos_os_periodos(cenario):
    for de in (MES, somar_meses(MES, -1), somar_meses(MES, -5)):
        tabela = relatorio(cenario, "despesas", de=de, ate=somar_meses(MES, 6))
        soma = sum(i.valores[-1] for i in [*tabela.linhas, *tabela.totais[:-1]])
        assert soma == tabela.totais[-1].valores[-1]
        categorias = relatorio(cenario, "categorias", de=de, ate=somar_meses(MES, 6))
        assert categorias.totais[0].valores[1] == soma


def test_credito_maior_que_o_gasto_fica_a_vista(ana, relogio):
    """O orçamento mostra zero, nunca gasto negativo. O relatório explica a diferença."""
    relogio(date(2026, 11, 10))
    compra = nova_compra(ana, 10_000)
    relogio(date(2026, 12, 23))
    preparar(ana)
    compras.estornar(ana, compra.pk, chave=uuid4(), valor=10_000, ip=IP)
    assert total_gasto(quadro(ana, MES)) == 0
    tabela = relatorio(ana, "despesas", de=MES)
    assert [i.valores[-1] for i in tabela.linhas] == [-10_000]
    assert tabela.totais[0].valores[0].startswith("Crédito maior")
    assert [i.valores[-1] for i in tabela.totais] == [10_000, 0]


def test_receitas_e_resultado_do_mes(cenario):
    assert relatorio(cenario, "receitas").totais[0].valores[-1] == 60_000
    assert resumir(cenario)["recebido_no_mes"] == 60_000
    dezembro = relatorio(cenario, "receitas-e-despesas").linhas[-1]
    assert dezembro.valores == (MES, 60_000, 62_500, -2_500)
    assert dezembro.alerta == "Gastou mais do que recebeu: R$ 25,00"


def test_previsto_mostra_cancelada_sem_contar(cenario):
    tabela = relatorio(cenario, "previsto", de=MES)
    assert "Cancelada" in [i.valores[4] for i in tabela.linhas]
    receitas_, despesas_ = (t.valores[5:] for t in tabela.totais)
    assert receitas_ == (180_000, 60_000, 120_000, 0)
    assert despesas_ == (61_000, 34_500, 24_000, -2_500)
    pagos = Pagamento.objects.filter(estornado=False)
    assert despesas_[1] == sum(p.valor for p in pagos) == resumir(cenario)["pago_no_mes"]
    so_uma = relatorio(cenario, "previsto", natureza="receita", situacao="parcial")
    assert [i.valores[0] for i in so_uma.linhas] == ["Receita"]


def test_saldo_e_reserva_terminam_no_valor_de_hoje(cenario):
    historico = relatorio(cenario, "saldo")
    assert historico.linhas[-1].valores[3] == saldo(cenario)
    assert historico.linhas[0].valores[0] == date(2026, 9, 1)  # mês do saldo inicial
    dezembro = historico.linhas[-1].valores
    assert dezembro[1] - dezembro[2] == saldo(cenario) - historico.linhas[-2].valores[3]
    # O pagamento estornado não aparece como entrada nem como saída.
    assert dezembro[1:3] == (62_000, 5_000 + 17_500 + 9_000 + 12_000 + 4_000)
    guardado = relatorio(cenario, "reserva").linhas[-1].valores
    reserva_, objetivo_ = guardados(cenario)
    assert guardado == (MES, reserva_.total, objetivo_.total, 0, 7_000)


def test_parcelas_e_faturas_batem_com_as_telas(cenario):
    lista = extratos(cenario)
    telas = parcelamentos(cenario, lista, parcelas_total__gt=1)
    tabela = relatorio(cenario, "parcelamentos")
    assert tabela.totais[0].valores[-1] == sum(p.pendente for p in telas) == 50_000
    todas = relatorio(cenario, "faturas", ate=somar_meses(MES, 11))
    assert todas.totais[0].valores[-1] == obrigacao(cenario) == 50_000
    pagar_fatura(cenario, Compra.objects.get().parcelas.first().fatura, 4_000)
    todas = relatorio(cenario, "faturas", ate=somar_meses(MES, 11))
    assert todas.totais[0].valores[-2:] == (4_000, 46_000)


def test_economia_e_reembolsos(cenario):
    tabela = relatorio(cenario, "economia")
    assert [t.valores[-1] for t in tabela.totais] == [2_500, 1_000, 3_500]
    assert relatorio(cenario, "reembolsos").totais[0].valores[3:] == (6_000, 2_000, 4_000)


def test_guardado_e_investido(cenario):
    assert relatorio(cenario, "objetivos").totais[0].valores[3] == 7_000
    investidos = relatorio(cenario, "investimentos")
    assert investidos.totais[0].valores[4:] == (4_000, 0, 4_000)


def test_fluxo_projetado_continua_o_do_planejamento(cenario):
    resumo = resumir(cenario)
    tabela = relatorio(cenario, "fluxo")
    ate = [i for i in tabela.linhas if i.valores[0] <= resumo["limite"]]
    garantido = min(i.valores[5] for i in ate)
    assert garantido == fluxo(resumo)[-1].saldo
    ultimo = tabela.linhas[-1].valores
    assert ultimo[4] - ultimo[5] == 125_000  # faltam 40.000, estornou 5.000 e prevê 80.000
    assert tabela.totais[0].valores[4] == ultimo[4]


def test_filtros_somam_o_todo(cenario):
    inteiro = relatorio(cenario, "despesas").totais[-1].valores[-1]
    no_cartao = relatorio(cenario, "despesas", cartao=cartao(cenario))
    no_pix = relatorio(cenario, "despesas", forma="pix")
    assert no_cartao.totais[-1].valores[-1] == 20_000
    assert no_cartao.totais[-1].valores[-1] + no_pix.totais[-1].valores[-1] == inteiro
    dividida = relatorio(cenario, "despesas", responsabilidade="familiar")
    assert [i.valores[-1] for i in dividida.linhas] == [6_000]  # só a sua metade do jantar
    com_tipo = relatorio(cenario, "despesas", tipo="variavel")
    assert com_tipo.totais[-1].valores[-1] == no_pix.totais[-1].valores[-1]
    assert "não têm tipo" in com_tipo.notas[1]


def test_categoria_mae_inclui_as_subcategorias(ana, relogio):
    mae = categoria(ana, nome="Alimentação")
    filha = type(mae).objects.create(usuario=ana, nome="Feira", natureza="despesa", pai=mae)
    nova_despesa(ana, 1_000, categoria=mae)
    nova_despesa(ana, 2_000, categoria=filha)
    assert relatorio(ana, "despesas", categoria=mae).totais[-1].valores[-1] == 3_000
    assert relatorio(ana, "despesas", categoria=filha).totais[-1].valores[-1] == 2_000
