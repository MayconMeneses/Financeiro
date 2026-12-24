"""Pedidos realmente simultâneos, cada um em sua conexão."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from django.db import connections

from apps.cartoes.servicos import antecipacao, compras
from apps.contas import servicos
from apps.contas.limites import TentativasEmExcesso
from apps.contas.models import CodigoRecuperacao, Usuario
from apps.despesas import servicos as despesas
from apps.despesas.models import Despesa
from apps.despesas.servicos import estornar_pagamento
from apps.nucleo.tempo import hoje
from apps.planejamento import servicos as planejamento
from apps.planejamento.models import AjusteGuardar
from apps.recorrencias.servicos import gerar_pendentes
from apps.reservas.consultas import reservado
from tests.apoio import (
    cartao,
    destinar,
    dividir,
    evento,
    guardar,
    investir,
    nova_compra,
    nova_despesa,
    obrigacao,
    pagar,
    pagar_fatura,
    reembolsar,
    reserva,
    retirar,
    saldo,
)
from tests.conftest import SENHA, criar_usuario
from tests.test_recorrencias import criar as criar_recorrencia

pytestmark = pytest.mark.usefixtures("banco_real")


def simultaneos(quantidade, funcao):
    largada = Barrier(quantidade)

    def executar(n):
        try:
            largada.wait()
            funcao(n)
            return "ok"
        except Exception as erro:  # o tipo do erro é o resultado observado
            return type(erro).__name__
        finally:
            connections.close_all()

    with ThreadPoolExecutor(quantidade) as grupo:
        return sorted(grupo.map(executar, range(quantidade)))


def test_dois_primeiros_cadastros_ao_mesmo_tempo():
    r = simultaneos(
        4, lambda n: servicos.cadastrar_primeiro_usuario(f"u{n}@x.test", "U", SENHA, "127.0.0.1")
    )
    assert r == ["CadastroFechado"] * 3 + ["ok"]
    assert Usuario.objects.count() == 1


def test_mesmo_codigo_usado_ao_mesmo_tempo():
    usuario, codigos = servicos.cadastrar_primeiro_usuario("a@x.test", "A", SENHA, "127.0.0.1")
    r = simultaneos(
        3, lambda n: servicos.recuperar_senha("a@x.test", codigos[0], f"{SENHA} {n}", "127.0.0.1")
    )
    assert r == ["CredenciaisInvalidas"] * 2 + ["ok"]
    assert CodigoRecuperacao.objects.filter(usado_em__isnull=False).count() == 1


def test_tentativas_simultaneas_nao_escapam_do_limite():
    servicos.cadastrar_primeiro_usuario("a@x.test", "A", SENHA, "127.0.0.1")
    r = simultaneos(
        10, lambda n: servicos.verificar_acesso(None, "a@x.test", "errada", "127.0.0.1")
    )
    assert r.count("CredenciaisInvalidas") == 5
    assert r.count(TentativasEmExcesso.__name__) == 5


def test_dois_pagamentos_totais_ao_mesmo_tempo():
    ana = criar_usuario("Ana")
    despesa = nova_despesa(ana, 20_000)
    r = simultaneos(4, lambda n: pagar(ana, despesa, 20_000))
    assert r == ["OperacaoInvalida"] * 3 + ["ok"]
    assert saldo(ana) == 30_000


def test_mesmo_envio_e_mesmo_estorno_ao_mesmo_tempo():
    ana, chave = criar_usuario("Ana"), uuid4()
    despesa = nova_despesa(ana, 20_000)
    r = simultaneos(3, lambda n: pagar(ana, despesa, 5_000, chave=chave))
    assert r == ["OperacaoRepetida"] * 2 + ["ok"]
    pagamento = despesa.pagamentos.get()
    r = simultaneos(3, lambda n: estornar_pagamento(ana, pagamento.pk, "127.0.0.1"))
    assert r == ["OperacaoInvalida"] * 2 + ["ok"]
    assert saldo(ana) == 50_000


def test_recorrencia_gerada_ao_mesmo_tempo():
    ana = criar_usuario("Ana")
    recorrencia = criar_recorrencia(ana, primeira=hoje())
    esperado = Despesa.objects.count()
    Despesa.objects.all().delete()
    type(recorrencia).objects.update(gerado_ate=None)
    assert simultaneos(4, lambda n: gerar_pendentes(ana)) == ["ok"] * 4
    assert Despesa.objects.count() == esperado


def test_fatura_e_antecipacao_ao_mesmo_tempo():
    ana = criar_usuario("Ana", 500_000)
    compra = nova_compra(ana, 40_000, 4)
    fatura = compra.parcelas.first().fatura
    assert simultaneos(4, lambda n: pagar_fatura(ana, fatura, 10_000)) == [
        "OperacaoInvalida"
    ] * 3 + ["ok"]

    def antecipar(n):
        antecipacao.confirmar(
            ana, compra.pk, chave=uuid4(), numeros=[3, 4], valor=19_000, consultado_em=hoje(),
            data=hoje(), forma="pix", ip="127.0.0.1",
        )  # fmt: skip

    assert simultaneos(3, antecipar) == ["OperacaoInvalida"] * 2 + ["ok"]
    assert (saldo(ana), obrigacao(ana)) == (500_000 - 10_000 - 19_000, 10_000)


def test_compras_simultaneas_na_mesma_fatura_nova():
    ana = criar_usuario("Ana")
    cartao(ana)
    assert simultaneos(4, lambda n: nova_compra(ana, 10_000, 2)) == ["ok"] * 4
    assert obrigacao(ana) == 40_000


def test_pagar_tudo_enquanto_a_fatura_cresce():
    ana = criar_usuario("Ana", 500_000)
    fatura = nova_compra(ana, 10_000).parcelas.get().fatura
    acoes = [lambda: pagar_fatura(ana, fatura, 10_000), lambda: nova_compra(ana, 5_000)]
    assert simultaneos(2, lambda n: acoes[n]()) == ["ok"] * 2
    assert (saldo(ana), obrigacao(ana)) == (490_000, 5_000)


def test_trocar_o_cartao_da_compra_ao_mesmo_tempo():
    ana = criar_usuario("Ana", 500_000)
    inter, nubank = cartao(ana, "Inter"), cartao(ana)

    def mover(compra, destino):
        dados = {c: getattr(compra, c) for c in compras.CAMPOS} | {"cartao": destino}
        compras.editar(ana, compra.pk, dados, primeira=None, valor_parcela=None, ip="127.0.0.1")

    for _ in range(3):  # cruzadas: uma trava invertida acabaria em impasse
        a, b = nova_compra(ana, 10_000, onde=inter), nova_compra(ana, 10_000, onde=nubank)
        acoes = [lambda a=a: mover(a, nubank), lambda b=b: mover(b, inter)]
        assert simultaneos(2, lambda n, acoes=acoes: acoes[n]()) == ["ok"] * 2
    assert obrigacao(ana) == 60_000

    c = nova_compra(ana, 20_000, onde=inter)
    fatura = c.parcelas.get().fatura
    acoes = [lambda: mover(c, nubank), lambda: pagar_fatura(ana, fatura, 20_000)]
    resultado = simultaneos(2, lambda n: acoes[n]())
    assert resultado in (["ok", "ok"], ["OperacaoInvalida", "ok"])
    pago = 500_000 - saldo(ana)
    assert obrigacao(ana) == 80_000 - pago


def test_dois_reembolsos_totais_ao_mesmo_tempo():
    ana = criar_usuario("Ana")
    divisao = dividir(ana, nova_despesa(ana, 20_000), 8_000)
    r = simultaneos(4, lambda n: reembolsar(ana, divisao, 8_000))
    assert r == ["OperacaoInvalida"] * 3 + ["ok"]
    assert saldo(ana) == 58_000


def test_reembolso_e_cancelamento_ao_mesmo_tempo():
    """Nunca sobra uma conta cancelada com reembolso recebido."""
    ana = criar_usuario("Ana")
    for conta, cancelar in (
        (nova_despesa(ana, 20_000), despesas.cancelar), (nova_compra(ana, 20_000), compras.cancelar)
    ):  # fmt: skip
        divisao = dividir(ana, conta, 8_000)
        acoes = [
            lambda d=divisao: reembolsar(ana, d, 8_000),
            lambda c=conta, f=cancelar: f(ana, c.pk, "127.0.0.1"),
        ]
        assert simultaneos(2, lambda n, a=acoes: a[n]()) == ["OperacaoInvalida", "ok"]


def test_duas_abas_ajustam_o_plano_uma_vez():
    ana = criar_usuario("Ana")
    assert simultaneos(4, lambda n: planejamento.atualizar(ana)) == ["ok"] * 4
    assert list(AjusteGuardar.objects.values_list("anterior", "novo")) == [(0, 25_000)]
    ajuste = AjusteGuardar.objects.get()
    r = simultaneos(3, lambda n: planejamento.desfazer(ana, ajuste.pk, "127.0.0.1"))
    assert r == ["OperacaoInvalida"] * 2 + ["ok"]


def test_guardar_e_retirar_tudo_ao_mesmo_tempo():
    ana = criar_usuario("Ana")
    r = reserva(ana)
    assert simultaneos(3, lambda n: guardar(ana, r, 50_000)) == ["OperacaoInvalida"] * 2 + ["ok"]
    assert reservado(ana) == 50_000
    assert simultaneos(3, lambda n: retirar(ana, r, 50_000)) == ["OperacaoInvalida"] * 2 + ["ok"]
    assert reservado(ana) == 0


def test_mesma_economia_destinada_ao_mesmo_tempo():
    ana = criar_usuario("Ana")
    conta = nova_despesa(ana, 20_000)
    pagar(ana, conta, 17_500, quitar=True)
    r = simultaneos(3, lambda n: destinar(ana, conta, 2_500, "despesas"))
    assert r == ["OperacaoInvalida"] * 2 + ["ok"]
    assert reservado(ana) == 2_500


def test_dois_resgates_totais_ao_mesmo_tempo():
    ana = criar_usuario("Ana")
    inv = investir(ana, 10_000, existia=True)
    r = simultaneos(3, lambda n: evento(ana, inv, "resgate", 10_000))
    assert r == ["OperacaoInvalida"] * 2 + ["ok"]
    assert saldo(ana) == 60_000


def test_destinar_enquanto_o_pagamento_e_estornado():
    """As duas ordens valem, sem travar uma à outra e sem deixar economia inexistente oculta."""
    ana = criar_usuario("Ana")
    conta = nova_despesa(ana, 20_000)
    pagamento = pagar(ana, conta, 17_500, quitar=True)
    acoes = [
        lambda: destinar(ana, conta, 2_500, "despesas"),
        lambda: estornar_pagamento(ana, pagamento.pk, "127.0.0.1"),
        lambda: planejamento.atualizar(ana),
    ]
    r = simultaneos(3, lambda n: acoes[n]())
    assert r in (["ok"] * 3, ["OperacaoInvalida", "ok", "ok"])
    assert saldo(ana) == 50_000
