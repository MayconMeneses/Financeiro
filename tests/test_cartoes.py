"""Cenários 3 a 6 e as regras do cartão, pelos serviços reais."""

from datetime import date
from uuid import uuid4

import pytest

from apps.caixa.servicos import OperacaoInvalida
from apps.cartoes.consultas import extrato_de, extratos, parcelamentos
from apps.cartoes.models import Compra, Fatura
from apps.cartoes.servicos import antecipacao, compras, faturas
from apps.despesas.models import Despesa
from apps.painel.resumo import resumir
from tests import apoio
from tests.apoio import IP, nova_compra, nova_despesa, obrigacao, pagar_fatura, saldo

pytestmark = pytest.mark.django_db
NOV, DEZ, JAN = date(2026, 11, 1), date(2026, 12, 1), date(2027, 1, 1)


def antecipar(usuario, compra, numeros, valor, forma="pix", chave=None):
    return antecipacao.confirmar(
        usuario, compra.pk, chave=chave or uuid4(), numeros=numeros, valor=valor,
        consultado_em=apoio.hoje(), data=apoio.hoje(), forma=forma, ip=IP,
    )  # fmt: skip


def parcelamento_antigo(usuario, **extra):
    """12 x R$ 100,00 com quatro pagas antes de usar o sistema."""
    opcoes = {
        "data": None, "pagas_antes": 4, "existente": True, "primeira": JAN, "parcela": 10_000,
    } | extra  # fmt: skip
    return nova_compra(usuario, 120_000, 12, **opcoes)


def situacoes(usuario):
    return {(e.fatura.cartao.nome, e.fatura.competencia): e.situacao for e in extratos(usuario)}


def test_cenarios_3_e_4(ana, relogio):
    compra = nova_compra(ana, 30_000)
    assert (saldo(ana), obrigacao(ana)) == (50_000, 30_000)
    fatura = compra.parcelas.get().fatura
    assert (fatura.fechamento, fatura.vencimento) == (date(2027, 1, 1), date(2027, 1, 7))
    pagar_fatura(ana, fatura, 30_000)
    assert (saldo(ana), obrigacao(ana)) == (20_000, 0)
    assert not Despesa.objects.exists()
    with pytest.raises(OperacaoInvalida, match="não tem valor"):
        pagar_fatura(ana, fatura, 1)


def test_cenario_5_parcelamento_existente(ana, relogio):
    compra = parcelamento_antigo(ana)
    p = parcelamentos(ana, extratos(ana))[0]
    assert (p.pagas, len(p.pendentes), p.pendente) == (4, 8, 80_000)
    assert [x.numero for x in p.pendentes] == list(range(5, 13))
    assert p.termino == date(2027, 8, 7)
    assert saldo(ana) == 50_000
    pagar_fatura(ana, compra.parcelas.first().fatura, 10_000)
    p = parcelamentos(ana, extratos(ana))[0]
    assert (p.pagas, p.pendente) == (5, 70_000)


def test_cenario_5_compra_nova_em_12_vezes(ana, relogio):
    nova_compra(ana, 120_000, 12)
    e = extratos(ana)
    assert obrigacao(ana) == 120_000
    assert sum(x.restante for x in e if x.exigivel) == 10_000


def test_cenario_6_antecipacao_paga_na_hora(ana, relogio):
    apoio.nova_receita(
        ana, 100_000, recebida={"valor": 100_000, "data": apoio.hoje(), "forma": "pix"}
    )
    compra = parcelamento_antigo(ana)
    chave = uuid4()
    a = antecipar(ana, compra, list(range(5, 13)), 73_000, chave=chave)
    assert (a.nominal, a.valor, a.economia) == (80_000, 73_000, 7_000)
    assert (saldo(ana), obrigacao(ana)) == (77_000, 0)
    p = parcelamentos(ana, extratos(ana))[0]
    assert (p.antecipadas, p.pendente) == (8, 0)
    with pytest.raises(OperacaoInvalida, match="não pode mais"):
        antecipar(ana, compra, [5], 10_000)
    antecipacao.desfazer(ana, a.pk, IP)
    assert (saldo(ana), obrigacao(ana)) == (150_000, 80_000)
    with pytest.raises(OperacaoInvalida, match="já foi desfeita"):
        antecipacao.desfazer(ana, a.pk, IP)


def test_cenario_6_antecipacao_na_fatura(ana, relogio):
    compra = parcelamento_antigo(ana)
    a = antecipar(ana, compra, [11, 12], 19_000, forma=None)
    assert (saldo(ana), obrigacao(ana)) == (50_000, 60_000 + 19_000)
    atual = next(e for e in extratos(ana) if e.fatura.competencia == JAN)
    assert atual.total == 10_000 + 19_000
    pagar_fatura(ana, atual.fatura, 29_000)
    assert (saldo(ana), obrigacao(ana)) == (21_000, 50_000)
    antecipacao.desfazer(ana, a.pk, IP)  # a fatura ainda está aberta: vira crédito
    assert obrigacao(ana) == 70_000 - 19_000


def test_parcela_de_fatura_fechada_nao_antecipa(ana, relogio):
    compra = parcelamento_antigo(ana, primeira=DEZ)
    assert [p.numero for p in antecipacao.antecipaveis(compra)] == list(range(6, 13))


def test_somas_nao_se_multiplicam(ana, relogio):
    fatura = nova_compra(ana, 10_000).parcelas.get().fatura
    nova_compra(ana, 5_000)
    for tipo, valor in (("inicial", 7_000), ("encargo", 300), ("credito", 1_000)):
        faturas.ajustar(ana, fatura.pk, chave=uuid4(), tipo=tipo, valor=valor, descricao="", ip=IP)
    pagar_fatura(ana, fatura, 4_000)
    pagar_fatura(ana, fatura, 2_000)
    e = extrato_de(fatura)
    assert (e.total, e.pago, e.restante) == (21_300, 6_000, 15_300)


def test_fechamento_troca_a_situacao_e_o_destino(ana, relogio):
    inter = apoio.cartao(ana, "Inter")
    nova_compra(ana, 10_000, onde=inter)
    assert situacoes(ana) == {("Inter", DEZ): "aberta"}
    relogio(date(2026, 12, 24))
    nova_compra(ana, 5_000, onde=inter)
    assert situacoes(ana) == {("Inter", DEZ): "pendente", ("Inter", JAN): "aberta"}
    relogio(date(2027, 1, 2))
    assert situacoes(ana)["Inter", DEZ] == "atrasada"


def test_pagamento_parcial_estorno_e_excesso(ana, relogio):
    fatura = nova_compra(ana, 30_000).parcelas.get().fatura
    pagamento = pagar_fatura(ana, fatura, 10_000)
    with pytest.raises(OperacaoInvalida, match="passa do que falta"):
        pagar_fatura(ana, fatura, 20_001)
    relogio(date(2027, 1, 1))
    assert extrato_de(fatura).situacao == "parcial"
    faturas.estornar_pagamento(ana, pagamento.pk, IP)
    assert (extrato_de(fatura).restante, saldo(ana)) == (30_000, 50_000)
    with pytest.raises(OperacaoInvalida, match="já foi estornado"):
        faturas.estornar_pagamento(ana, pagamento.pk, IP)


def test_estorno_depois_do_pagamento_vira_credito(ana, relogio):
    compra = nova_compra(ana, 30_000)
    fatura = compra.parcelas.get().fatura
    pagar_fatura(ana, fatura, 30_000)
    relogio(date(2027, 1, 10))
    with pytest.raises(OperacaoInvalida, match="Registre um estorno"):
        compras.cancelar(ana, compra.pk, IP)
    compras.estornar(ana, compra.pk, chave=uuid4(), valor=30_000, ip=IP)
    with pytest.raises(OperacaoInvalida, match="passa do valor"):
        compras.estornar(ana, compra.pk, chave=uuid4(), valor=1, ip=IP)
    assert (saldo(ana), obrigacao(ana)) == (20_000, 0)
    nova_compra(ana, 40_000)
    assert obrigacao(ana) == 10_000
    assert extrato_de(fatura).situacao == "paga"


def test_fatura_paga_e_protegida(ana, relogio):
    fatura = nova_compra(ana, 30_000).parcelas.get().fatura
    pagar_fatura(ana, fatura, 30_000)
    nova_compra(ana, 1_000)  # ainda aberta: aceita
    pagar_fatura(ana, fatura, 1_000)
    relogio(date(2027, 1, 5))
    with pytest.raises(OperacaoInvalida, match="já está paga"):
        nova_compra(ana, 1_000, primeira=JAN)


def test_cancelar_e_editar_sem_historico(ana, relogio):
    compra = nova_compra(ana, 30_000, 3)
    dados = {c: getattr(compra, c) for c in compras.CAMPOS}
    dados |= {"valor_total": 10_000, "cartao": apoio.cartao(ana, "Inter")}
    compras.editar(ana, compra.pk, dados, primeira=None, valor_parcela=None, ip=IP)
    assert obrigacao(ana) == 10_000
    assert {e.fatura.cartao.nome for e in extratos(ana) if e.restante} == {"Inter"}
    compras.cancelar(ana, compra.pk, IP)
    assert obrigacao(ana) == 0
    with pytest.raises(OperacaoInvalida, match="cancelada"):
        compras.cancelar(ana, compra.pk, IP)


def test_com_pagamento_so_os_textos_mudam(ana, relogio):
    compra = nova_compra(ana, 30_000)
    pagar_fatura(ana, compra.parcelas.get().fatura, 1_000)
    dados = {c: getattr(compra, c) for c in compras.CAMPOS}
    with pytest.raises(OperacaoInvalida, match="já tem pagamento"):
        compras.editar(ana, compra.pk, dados, primeira=None, valor_parcela=None, ip=IP)
    compras.editar(ana, compra.pk, {"descricao": "Feira"}, primeira=None, valor_parcela=None, ip=IP)
    assert Compra.objects.get().descricao == "Feira"
    assert obrigacao(ana) == 29_000


def test_mudar_o_fechamento_so_afeta_abertas(ana, relogio):
    inter = apoio.cartao(ana, "Inter")
    nova_compra(ana, 20_000, 2, onde=inter)
    relogio(date(2026, 12, 26))
    dados = {c: getattr(inter, c) for c in faturas.CAMPOS} | {"dia_fechamento": 28}
    faturas.salvar_cartao(ana, inter.pk, dados, IP)
    datas = list(Fatura.objects.filter(cartao=inter).values_list("fechamento", flat=True))
    assert datas == [date(2026, 12, 24), date(2027, 1, 28)]
    # Dezembro já fechou com a data antiga: a compra de 26/12 não volta para ela.
    inter.refresh_from_db()
    nova_compra(ana, 5_000, onde=inter)
    assert [e.total for e in extratos(ana)] == [10_000, 15_000]


def test_compra_antiga_pede_a_fatura(ana, relogio):
    with pytest.raises(OperacaoInvalida, match="Parcelamentos existentes"):
        nova_compra(ana, 1_000, data=date(2026, 9, 1))
    nova_compra(ana, 1_000, data=date(2026, 9, 1), primeira=JAN)
    assert Compra.objects.count() == 1


def test_regra_a_com_faturas(ana, relogio):
    """Exemplo do plano: fechada de R$ 300,00 e atual de R$ 150,00 descontam R$ 450,00."""
    inter = apoio.cartao(ana, "Inter")
    nova_compra(ana, 30_000, onde=inter)
    relogio(date(2026, 12, 24))
    nova_compra(ana, 30_000, 2, onde=inter)
    r = resumir(ana)
    assert (r["livre"].faturas, r["livre"].atrasadas, r["parcelas_futuras"]) == (45_000, 0, 15_000)
    assert r["livre"].total == 5_000
    relogio(date(2027, 1, 10))
    r = resumir(ana)
    assert (r["livre"].faturas, r["livre"].atrasadas) == (45_000, 0)
    nova_despesa(ana, 6_000)
    assert resumir(ana)["orientacao"].falta_para_fechar == 1_000


def test_assinatura_no_cartao_so_entra_quando_a_data_chega(ana, relogio):
    from tests.test_recorrencias import criar

    opcoes = {"cartao": apoio.cartao(ana), "forma": "", "primeira": date(2026, 12, 25)}
    criar(ana, valor=4_000, **opcoes)
    assert not Compra.objects.exists()
    relogio(date(2027, 1, 26))
    from apps.recorrencias.servicos import gerar_pendentes

    assert (gerar_pendentes(ana), gerar_pendentes(ana)) == (2, 0)
    assert not Despesa.objects.exists()
    assert obrigacao(ana) == 8_000
    assert sorted(e.fatura.competencia for e in extratos(ana)) == [JAN, date(2027, 2, 1)]
