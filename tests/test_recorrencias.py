from datetime import date, timedelta
from uuid import uuid4

import pytest

from apps.despesas.models import Despesa
from apps.nucleo import tempo
from apps.recorrencias import servicos
from tests.apoio import IP, categoria, pagar

pytestmark = pytest.mark.django_db


@pytest.fixture
def relogio(monkeypatch):
    """Controla a data de hoje em todos os módulos que geram ou avaliam contas."""

    def definir(dia: date):
        for alvo in ("apps.recorrencias.servicos.hoje", "apps.despesas.models.hoje"):
            monkeypatch.setattr(alvo, lambda: dia)

    definir(date(2027, 1, 5))
    return definir


def criar(usuario, **troca):
    dados = {
        "descricao": "Internet", "categoria": categoria(usuario), "tipo": "fixa", "valor": 10_000,
        "valor_estimado": False, "forma": "boleto", "responsabilidade": "pessoal",
        "frequencia": "mensal", "intervalo_dias": None, "primeira": date(2027, 1, 31),
        "termina_em": None, "cartao": None,
    } | troca  # fmt: skip
    return servicos.criar(usuario, dados, chave=uuid4(), ip=IP)


def vencimentos():
    return list(Despesa.objects.order_by("vencimento").values_list("vencimento", flat=True))


def test_gera_uma_vez_e_continua_com_o_tempo(ana, relogio):
    criar(ana)
    assert vencimentos() == [date(2027, 1, 31), date(2027, 2, 28)]
    assert servicos.gerar_pendentes(ana) == 0
    relogio(date(2027, 3, 10))
    assert servicos.gerar_pendentes(ana) == 2
    assert vencimentos()[2:] == [date(2027, 3, 31), date(2027, 4, 30)]


def test_conta_excluida_nao_volta(ana, relogio):
    criar(ana)
    Despesa.objects.filter(vencimento=date(2027, 2, 28)).delete()
    relogio(date(2027, 1, 20))
    servicos.gerar_pendentes(ana)
    assert date(2027, 2, 28) not in vencimentos()


def test_data_final_limita(ana, relogio):
    criar(ana, termina_em=date(2027, 2, 1))
    assert vencimentos() == [date(2027, 1, 31)]


def test_novo_valor_e_encerramento_poupam_contas_pagas(ana, relogio):
    r = criar(ana, primeira=date(2027, 1, 5), frequencia="semanal")
    primeira, segunda = Despesa.objects.order_by("vencimento")[:2]
    pagar(ana, primeira, 3_000, data=tempo.hoje() - timedelta(days=1))
    alteradas = servicos.alterar_valor(ana, r.pk, 12_000, IP)
    primeira.refresh_from_db()
    segunda.refresh_from_db()
    assert (primeira.previsto, segunda.previsto) == (10_000, 12_000)
    assert servicos.encerrar(ana, r.pk, IP) == alteradas
    assert Despesa.objects.get() == primeira
    relogio(date(2027, 6, 1))
    assert servicos.gerar_pendentes(ana) == 0
