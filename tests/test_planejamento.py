"""Orçamento, dinheiro livre completo, insuficiência (cenário 10) e regra F (cenário 11)."""

from datetime import date, timedelta

import pytest

from apps.caixa.servicos import OperacaoInvalida
from apps.cartoes.servicos import antecipacao, compras
from apps.despesas.models import Despesa
from apps.orcamento import servicos as orcamento
from apps.orcamento.consultas import quadro
from apps.orcamento.models import OrcamentoVersao
from apps.painel.resumo import resumir
from apps.planejamento import consultas, servicos
from apps.planejamento.models import AjusteGuardar, PlanoGuardar
from tests import apoio
from tests.apoio import (
    IP,
    categoria,
    dividir,
    nova_compra,
    nova_despesa,
    nova_receita,
    orcar,
    pagar,
)  # fmt: skip
from tests.conftest import criar_usuario

pytestmark = pytest.mark.django_db
DIA = date(2026, 12, 10)


@pytest.fixture(autouse=True)
def em_dezembro(relogio):
    relogio(DIA)


def linha(usuario, nome, dia=DIA):
    return next(i.linha for i in quadro(usuario, dia) if i.categoria.nome == nome)


def test_dinheiro_livre_do_exemplo_aprovado(db):
    ana = criar_usuario("Ana", 300_000)
    nova_receita(ana, data=date(2026, 12, 28))
    nova_despesa(ana, 35_000, date(2026, 12, 20), categoria=categoria(ana, nome="Moradia"))
    nova_compra(ana, 45_000, categoria=categoria(ana, nome="Lazer"))
    orcar(ana, "Alimentação", 60_000)
    comida = categoria(ana, nome="Alimentação")
    conta = nova_despesa(ana, 20_000, DIA, categoria=comida)
    pagar(ana, conta, 20_000)
    livre = resumir(ana)["livre"]
    assert (livre.a_vencer, livre.faturas, livre.orcamento_essencial) == (35_000, 45_000, 40_000)
    assert (livre.saldo, livre.total) == (280_000, 160_000)


def test_nada_e_descontado_duas_vezes(ana):
    orcar(ana, "Energia", 20_000)
    energia = categoria(ana, nome="Energia")
    assert resumir(ana)["livre"].total == 30_000
    conta = nova_despesa(ana, 20_000, DIA, categoria=energia)
    assert resumir(ana)["livre"].total == 30_000  # sai do orçamento e entra nas contas
    pagar(ana, conta, 17_500, quitar=True)
    assert resumir(ana)["livre"].total == 32_500  # a economia fica livre
    assert linha(ana, "Energia").restante == 2_500


def test_compra_essencial_no_cartao_abate_o_orcamento(ana):
    orcar(ana, "Alimentação", 20_000)
    nova_compra(ana, 5_000, categoria=categoria(ana, nome="Alimentação"))
    livre = resumir(ana)["livre"]
    assert (livre.faturas, livre.orcamento_essencial, livre.total) == (5_000, 15_000, 30_000)


def test_parcelada_conta_uma_parcela_por_mes(ana):
    lazer = categoria(ana, nome="Lazer")
    c = nova_compra(ana, 120_000, 12, categoria=lazer)
    meses = [date(2026, 12, 1), date(2027, 1, 1), date(2027, 11, 1)]
    assert [linha(ana, "Lazer", m).gasto.gasto for m in meses] == [10_000] * 3
    assert "Lazer" not in {i.categoria.nome for i in quadro(ana, date(2027, 12, 1))}
    dividir(ana, c, 60_000)
    assert linha(ana, "Lazer").gasto.gasto == 5_000
    antecipacao.confirmar(
        ana, c.pk, chave=apoio.uuid4(), numeros=[11, 12], valor=18_000, consultado_em=DIA,
        data=DIA, forma="pix", ip=IP,
    )  # fmt: skip
    assert linha(ana, "Lazer", meses[2]).gasto.gasto == 4_000
    compras.estornar(ana, c.pk, chave=apoio.uuid4(), valor=2_000, ip=IP)
    assert linha(ana, "Lazer").gasto.gasto == 3_000


def test_subcategoria_soma_na_mae_uma_vez(ana):
    lazer = categoria(ana, nome="Lazer")
    cinema = type(lazer).objects.create(usuario=ana, natureza="despesa", nome="Cinema", pai=lazer)
    orcar(ana, "Lazer", 10_000)
    nova_despesa(ana, 4_000, DIA, categoria=cinema)
    assert linha(ana, "Lazer").gasto.usado == 4_000
    orcar(ana, "Cinema", 3_000)
    assert (linha(ana, "Lazer").gasto.usado, linha(ana, "Cinema").excesso) == (0, 1_000)


def test_sugestao_so_vale_aprovada_e_neste_mes(ana):
    orcar(ana, "Alimentação", 10_000)
    orcar(ana, "Lazer", 6_000)
    orcar(ana, "Saúde e medicamentos", 9_000)
    comida = categoria(ana, nome="Alimentação")
    nova_despesa(ana, 14_000, DIA, categoria=comida)
    cortes = orcamento.sugerir(quadro(ana, DIA), comida.pk)
    assert [(i.categoria.nome, v) for i, v in cortes] == [("Lazer", 4_000)]
    assert OrcamentoVersao.objects.count() == 3  # sugerir não grava
    visto = orcamento.assinatura(cortes)
    orcar(ana, "Lazer", 5_000)
    with pytest.raises(OperacaoInvalida, match="números mudaram"):
        orcamento.aplicar_sugestao(ana, comida, visto=visto, ip=IP)
    visto = orcamento.assinatura(orcamento.sugerir(quadro(ana, DIA), comida.pk))
    orcamento.aplicar_sugestao(ana, comida, visto=visto, ip=IP)
    assert (linha(ana, "Alimentação").orcado, linha(ana, "Lazer").orcado) == (14_000, 1_000)
    janeiro = date(2027, 1, 1)
    assert linha(ana, "Lazer", janeiro).orcado == 5_000
    with pytest.raises(OperacaoInvalida, match="mês passado"):
        orcar(ana, "Lazer", 1, mes=date(2026, 11, 1))


def test_cenario_10_mostra_o_deficit_sem_alterar_nada(ana):
    nova_despesa(ana, 45_000, DIA, categoria=categoria(ana, nome="Moradia"))
    nova_despesa(ana, 15_000, DIA + timedelta(days=5), categoria=categoria(ana, nome="Lazer"))
    antes = list(Despesa.objects.values())
    r = servicos.atualizar(ana)
    quadro_ = consultas.insuficiencia(r)
    assert quadro_["deficit"] == 10_000
    assert [d.categoria.nome for d in quadro_["prioritarias"]] == ["Moradia"]
    assert [(s.valor, s.deficit_depois) for s in quadro_["sugestoes"]] == [(15_000, 0)]
    visao = consultas.ate_o_recebimento(r)
    assert [p.saldo for p in visao["passos"]] == [5_000, -10_000]
    assert visao["primeiro_negativo"].valor == 15_000
    assert list(Despesa.objects.values()) == antes
    assert (r["plano"].valor, r["para_gastar"]) == (0, -10_000)


def test_atrasada_vem_primeiro_e_fatura_aparece(ana):
    lazer = categoria(ana, nome="Lazer")
    nova_despesa(ana, 10_000, DIA - timedelta(days=3), categoria=lazer)
    nova_compra(ana, 60_000, categoria=lazer)
    falta = consultas.insuficiencia(servicos.atualizar(ana))
    assert (falta["deficit"], len(falta["prioritarias"]), falta["sugestoes"]) == (20_000, 1, [])
    assert [e.restante for e in falta["faturas"]] == [60_000]


def test_aviso_quando_o_plano_nasceu_com_sobra_maior(ana):
    assert servicos.atualizar(ana)["plano_pela_sobra"] is None
    nova_despesa(ana, 30_000, DIA)
    r = servicos.atualizar(ana)
    assert (r["plano"].valor, r["para_gastar"], r["plano_pela_sobra"]) == (20_000, 0, 10_000)
    servicos.recalcular(ana, IP)
    r = servicos.atualizar(ana)
    assert (r["para_gastar"], r["plano_pela_sobra"]) == (10_000, None)


def test_mes_inclui_antecipacao_na_hora_e_reembolso(ana):
    c = nova_compra(ana, 30_000, 3)
    antecipacao.confirmar(
        ana, c.pk, chave=apoio.uuid4(), numeros=[3], valor=9_000, consultado_em=DIA,
        data=DIA, forma="pix", ip=IP,
    )  # fmt: skip
    apoio.reembolsar(ana, dividir(ana, c, 5_000), 2_000)
    mes = consultas.visao_do_mes(ana, DIA.replace(day=1))
    assert (mes["pago"], mes["reembolsado"], mes["recebido"]) == (9_000, 2_000, 0)


def test_fatura_quitada_nao_gera_linha_nem_alerta(ana):
    fatura = nova_compra(ana, 10_000).parcelas.get().fatura
    apoio.pagar_fatura(ana, fatura, 10_000)
    r = servicos.atualizar(ana)
    assert r["todas_faturas"] == []
    assert consultas.fluxo(r) == []


def test_cenario_11_o_plano_cai_so_o_necessario(ana):
    r = servicos.atualizar(ana)
    assert (r["plano"].valor, r["para_gastar"]) == (25_000, 25_000)
    PlanoGuardar.objects.update(valor=30_000)
    nova_despesa(ana, 38_000, DIA)  # sobra 120: estouro de 180 sobre os 300 planejados
    r = servicos.atualizar(ana)
    assert (r["plano"].valor, r["para_gastar"]) == (12_000, 0)
    nova_despesa(ana, 22_000, DIA)  # estouro de 400 no total
    r = servicos.atualizar(ana)
    o = r["orientacao"]
    assert (r["plano"].valor, o.falta_para_fechar, o.falta_para_meta) == (0, 10_000, 15_000)


def test_gastar_a_parte_livre_nao_reduz_e_reabrir_nao_grava(ana):
    servicos.atualizar(ana)
    nova_despesa(ana, 10_000, DIA)
    for _ in range(3):
        r = servicos.atualizar(ana)
    assert (r["plano"].valor, r["para_gastar"]) == (25_000, 15_000)
    assert AjusteGuardar.objects.count() == 1


def test_desfazer_fica_ate_religar(ana, relogio):
    servicos.atualizar(ana)
    nova_despesa(ana, 40_000, DIA)
    ajuste = servicos.atualizar(ana)["ultimo_ajuste"]
    assert (ajuste.anterior, ajuste.novo, ajuste.sobra) == (25_000, 10_000, 10_000)
    servicos.desfazer(ana, ajuste.pk, IP)
    r = servicos.atualizar(ana)
    assert (r["plano"].valor, r["para_gastar"]) == (25_000, -15_000)
    with pytest.raises(OperacaoInvalida, match="Só o último"):
        servicos.desfazer(ana, ajuste.pk, IP)
    servicos.religar(ana, IP)
    assert servicos.atualizar(ana)["plano"].valor == 10_000
    servicos.recalcular(ana, IP)
    assert servicos.atualizar(ana)["plano"].valor == 5_000
    relogio(date(2027, 1, 2))
    assert servicos.atualizar(ana)["plano"].automatico


def test_visao_do_mes_projeta_sem_gravar(ana):
    from apps.recorrencias import servicos as recorrencias
    from tests.test_recorrencias import criar

    criar(ana, valor=10_000, primeira=date(2026, 12, 15), frequencia="mensal")
    recorrencias.gerar_pendentes(ana)
    contas = Despesa.objects.count()
    junho = consultas.visao_do_mes(ana, date(2027, 6, 1))
    assert [(d, v) for d, _, v in junho["projetadas"]] == [(date(2027, 6, 15), 10_000)]
    assert junho["resultado"] == -10_000
    dezembro = consultas.visao_do_mes(ana, date(2026, 12, 1))
    assert (len(dezembro["despesas"]), dezembro["projetadas"]) == (1, [])
    assert Despesa.objects.count() == contas
