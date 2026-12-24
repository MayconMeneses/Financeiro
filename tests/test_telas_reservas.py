"""Telas de dinheiro guardado e suas ligações com Início, alertas e planejamento."""

from datetime import date
from uuid import uuid4

import pytest

from apps.alertas.consultas import Tipo, alertas
from apps.despesas import servicos as despesas
from apps.investimentos.models import EventoInvestimento, Investimento
from apps.nucleo.tempo import hoje
from apps.planejamento.consultas import insuficiencia, visao_do_mes
from apps.planejamento.servicos import atualizar
from apps.reservas.consultas import reservado
from apps.reservas.models import Alocacao, Cofre
from apps.sobras.models import Destinacao
from tests.apoio import (
    IP,
    categoria,
    destinar,
    guardar,
    investir,
    nova_compra,
    nova_despesa,
    objetivo,
    pagar,
    reserva,
    saldo,
)  # fmt: skip

pytestmark = pytest.mark.django_db


def texto(resposta):
    return " ".join(resposta.content.decode().split())


def quitada(usuario, pago=17_500):
    conta = nova_despesa(usuario, 20_000)
    pagar(usuario, conta, pago, quitar=True)
    return conta


@pytest.mark.parametrize("url", ["/reservas/", "/sobras/", "/investimentos/novo/"])
def test_sem_saldo_leva_a_configurar(cliente_ana, ana, url):
    ana.configuracao_set.all().delete()
    assert cliente_ana.get(url).url == "/saldo/"


def test_reserva_do_cadastro_ao_inicio(cliente_ana, ana):
    assert "Criar reserva" in texto(cliente_ana.get("/reservas/"))
    dados = {"chave": uuid4(), "etapa": "3", "meta": "1.000,00"}
    r = cliente_ana.post("/reservas/reserva/", dados, follow=True)
    cofre = Cofre.objects.get()
    assert "0%" in texto(r)
    envio = {"chave": uuid4(), "valor": "100"}
    cliente_ana.post(f"/reservas/{cofre.pk}/guardar/", envio)
    r = cliente_ana.post(f"/reservas/{cofre.pk}/guardar/", envio, follow=True)  # reenvio
    assert "Nada foi duplicado" in texto(r)
    assert reservado(ana) == 10_000
    inicio = texto(cliente_ana.get("/"))
    assert "Reserva e objetivos" in inicio
    assert "R$ 100,00 já guardados neste mês" in inicio
    assert "não fazem parte" not in inicio
    r = cliente_ana.post(f"/reservas/{cofre.pk}/guardar/", {"chave": uuid4(), "valor": "9999"})
    assert "sobra depois das contas" in r.context["form"].errors["valor"][0]
    r = cliente_ana.post(f"/reservas/{cofre.pk}/retirar/", {"chave": uuid4(), "valor": "10"})
    assert r.context["form"].errors["motivo"]
    dados = {"chave": uuid4(), "valor": "10", "motivo": "Remédio"}
    r = cliente_ana.post(f"/reservas/{cofre.pk}/retirar/", dados, follow=True)
    assert "Remédio" in texto(r)
    assert (reservado(ana), saldo(ana)) == (9_000, 50_000)


def test_objetivo_nome_repetido_edicao_e_arquivo(cliente_ana, ana):
    dados = {"chave": uuid4(), "nome": "Celular", "meta": "900", "prioridade": "1"}
    cliente_ana.post("/reservas/objetivos/novo/", dados)
    r = cliente_ana.post("/reservas/objetivos/novo/", dados | {"nome": "CELULAR"})
    assert "Já existe" in texto(r)
    o = Cofre.objects.get()
    r = cliente_ana.post(f"/reservas/{o.pk}/editar/", dados | {"meta": "800"}, follow=True)
    assert "R$ 800,00" in texto(r)
    r = cliente_ana.post("/reservas/objetivos/novo/", dados | {"nome": "X", "meta": "0"})
    assert r.context["form"].errors["meta"]
    r = cliente_ana.post(f"/reservas/{o.pk}/arquivar/", follow=True)
    assert "Objetivos arquivados" in texto(r)
    assert cliente_ana.get(f"/reservas/{o.pk}/").status_code == 200
    assert cliente_ana.get(f"/reservas/{o.pk}/editar/").status_code == 302


def test_sugestao_aprovada_e_vencida(cliente_ana, ana):
    objetivo(ana, meta=10_000)
    visto = cliente_ana.get("/reservas/").context["visto"]
    guardar(ana, Cofre.objects.get(), 5_000)
    r = cliente_ana.post("/reservas/distribuir/", {"visto": visto}, follow=True)
    assert "Os números mudaram" in texto(r)
    assert Alocacao.objects.count() == 1
    visto = cliente_ana.get("/reservas/").context["visto"]
    cliente_ana.post("/reservas/distribuir/", {"visto": visto})
    assert reservado(ana) == 10_000


def test_orcamento_comprometido_avisa_e_nao_sugere(cliente_ana, ana):
    objetivo(ana, prazo=hoje())
    r = cliente_ana.get("/reservas/")
    assert "a mais do que o seu plano" in texto(r)
    nova_despesa(ana, 60_000)
    r = cliente_ana.get("/reservas/")
    assert "Seu orçamento está comprometido" in texto(r)
    assert r.context["partes"] == []


def test_investimento_pela_tela(cliente_ana, ana):
    r = reserva(ana)
    guardar(ana, r, 10_000)
    dados = {
        "chave": uuid4(), "nome": "Caixinha", "tipo": "caixinha", "cofre": r.pk, "valor": "150",
        "data": hoje(), "forma": "pix",
    }  # fmt: skip
    assert cliente_ana.post("/investimentos/novo/", dados).context["form"].errors["ja_existia"]
    dados |= {"ja_existia": "nao", "do_reservado": "on"}
    cliente_ana.post("/investimentos/novo/", dados)
    inv = Investimento.objects.get()
    assert (saldo(ana), reservado(ana), inv.saldo) == (35_000, 0, 15_000)
    url = f"/investimentos/{inv.pk}/"
    base = {"valor": "20", "data": hoje(), "forma": "pix"}
    resposta = cliente_ana.post(url + "resgatar/", base | {"chave": uuid4()})
    assert resposta.context["form"].errors["motivo"]
    resgate = base | {"chave": uuid4(), "motivo": "Farmácia", "reservado": "on"}
    cliente_ana.post(url + "resgatar/", resgate)
    cliente_ana.post(url + "resgatar/", resgate)  # reenvio
    assert (saldo(ana), reservado(ana)) == (37_000, 2_000)
    cliente_ana.post(url + "rendimento/", base | {"chave": uuid4(), "valor": "1,50"})
    cliente_ana.post(url + "saldo/", base | {"chave": uuid4(), "valor": "0"})
    pagina = texto(cliente_ana.get(url))
    assert "Farmácia" in pagina
    assert "Não informado" in pagina
    ultimo = EventoInvestimento.objects.first()
    cliente_ana.post(f"/investimentos/registros/{ultimo.pk}/estornar/")
    assert Investimento.objects.get().saldo == 13_150
    visao = visao_do_mes(ana, hoje())
    assert (len(visao["separados"]), visao["resultado"]) == (2, 0)


def test_acima_da_sobra_pede_confirmacao_na_tela(cliente_ana, ana):
    inv = investir(ana, 100, existia=True)
    url = f"/investimentos/{inv.pk}/aplicar/"
    dados = {"valor": "600", "data": hoje(), "forma": "pix"}
    r = cliente_ana.post(url, dados | {"chave": uuid4()})
    assert "ciente" in r.context["form"].fields
    assert saldo(ana) == 50_000
    cliente_ana.post(url, dados | {"chave": uuid4(), "ciente": "on"})
    assert saldo(ana) == -10_000


def test_sobra_pela_tela(cliente_ana, ana):
    conta = quitada(ana)
    r = cliente_ana.get("/sobras/")
    assert (r.context["total"], r.context["disponivel"]) == (2_500, 2_500)
    url = f"/sobras/{conta.pk}/destinar/"
    envio = {"chave": uuid4(), "valor": "25", "destino": "despesas"}
    assert (
        cliente_ana.post(url, envio | {"destino": "cofre:99999"}).context["form"].errors["destino"]
    )
    cliente_ana.post(url, envio)
    assert "não tem economia" in texto(cliente_ana.get(url, follow=True))
    assert "Despesas futuras" in texto(cliente_ana.get("/sobras/"))
    dados = {c: getattr(conta, c) for c in despesas.CAMPOS} | {"previsto": 18_000}
    despesas.editar(ana, conta.pk, dados, IP)
    assert "R$ 20,00 a mais" in texto(cliente_ana.get("/sobras/"))
    d = Destinacao.objects.get()
    cliente_ana.post(f"/sobras/destinos/{d.pk}/devolver/")
    assert reservado(ana) == 500
    cliente_ana.post(f"/sobras/destinos/{d.pk}/desfazer/")
    assert reservado(ana) == 0
    assert "Destinos encerrados" in texto(cliente_ana.get("/sobras/"))


def test_nenhuma_tela_aceita_registro_de_outra_pessoa_no_formulario(cliente_ana, ana, bruno):
    alheio, separado = objetivo(bruno), investir(bruno, 100, existia=True)
    conta = quitada(ana)
    for destino in (f"cofre:{alheio.pk}", f"investimento:{separado.pk}"):
        dados = {"chave": uuid4(), "valor": "1", "destino": destino}
        r = cliente_ana.post(f"/sobras/{conta.pk}/destinar/", dados)
        assert r.context["form"].errors["destino"]
    dados = {
        "chave": uuid4(), "nome": "X", "tipo": "caixinha", "cofre": alheio.pk, "valor": "1",
        "data": hoje(), "forma": "pix", "ja_existia": "sim",
    }  # fmt: skip
    assert cliente_ana.post("/investimentos/novo/", dados).context["form"].errors["cofre"]
    dados = {
        "chave": uuid4(), "nome": "X", "meta": "1", "prioridade": "1",
        "categoria": categoria(bruno).pk,
    }  # fmt: skip
    r = cliente_ana.post("/reservas/objetivos/novo/", dados)
    assert r.context["form"].errors["categoria"]


def test_alertas_novos(ana):
    r = reserva(ana, meta=100_000)
    o = objetivo(ana, meta=10_000)
    guardar(ana, o, 8_000)
    conta = quitada(ana)
    tipos = {a.tipo: a.texto for a in alertas(ana, atualizar(ana))}
    assert "80% da meta" in tipos[Tipo.META_PERTO]
    assert "R$ 1.000,00" in tipos[Tipo.RESERVA_ABAIXO]
    assert "Escolha o destino" in tipos[Tipo.ECONOMIA]
    destinar(ana, conta, 2_500, f"cofre:{r.pk}")
    guardar(ana, o, 2_000)
    tipos = {a.tipo for a in alertas(ana, atualizar(ana))}
    assert not tipos & {Tipo.META_PERTO, Tipo.ECONOMIA}


def test_insuficiencia_oferece_a_reserva_por_ultimo(ana):
    r = reserva(ana)
    guardar(ana, r, 10_000)
    investir(ana, 7_000, existia=True, cofre=r)
    investir(ana, 5_000, existia=True, cofre=r, liquidez="imediata")
    investir(ana, 2_000, existia=True, liquidez="imediata", nome="Avulsa")
    nova_despesa(ana, 55_000, categoria=categoria(ana, nome="Lazer"))
    falta = insuficiencia(atualizar(ana))
    assert falta["deficit"] == 15_000
    assert [s.valor for s in falta["sugestoes"]] == [55_000, 10_000, 5_000, 2_000]
    assert reservado(ana) == 10_000


def test_antecipar_avisa_sobre_o_reservado(cliente_ana, ana):
    guardar(ana, reserva(ana), 45_000)
    compra = nova_compra(ana, 9_000, 3)
    dados = {
        "chave": uuid4(), "parcelas": [2, 3], "valor": "60", "origem": "banco",
        "consultado_em": hoje(), "modo": "hora", "forma": "pix",
    }  # fmt: skip
    r = cliente_ana.post(f"/cartoes/compras/{compra.pk}/antecipar/", dados)
    assert "R$ 450,00 da reserva e dos objetivos" in texto(r)


def test_etapas_da_reserva(cliente_ana, ana, relogio):
    relogio(date(2026, 12, 23))
    ana.configuracao_set.update(data_inicial=date(2026, 9, 1))
    for mes in (9, 10, 11):
        nova_despesa(ana, 10_000, date(2026, mes, 5), categoria=categoria(ana, nome="Moradia"))
    r = cliente_ana.get(f"/reservas/{reserva(ana).pk}/")
    assert [falta for _, _, falta in r.context["etapas"]] == [10_000, 30_000, 60_000]
    assert "média dos últimos 3 meses completos" in texto(r)
