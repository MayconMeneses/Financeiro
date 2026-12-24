"""Percurso no Microsoft Edge: reserva, objetivo, investimento e cenário 9."""

from datetime import timedelta

import pytest
from playwright.sync_api import expect

from apps.contas.models import Usuario
from apps.despesas import servicos as despesas
from apps.nucleo.tempo import hoje
from tests.apoio import IP, guardar, investir, objetivo, pagar, reserva
from tests.apoio import nova_despesa as lancar
from tests.navegador import comecar, conferir

pytestmark = [pytest.mark.navegador, pytest.mark.usefixtures("banco_real")]


def test_guardar_separar_e_resgatar(pagina):
    comecar(pagina)
    pagina.get_by_text("Mais", exact=True).click()
    pagina.get_by_role("link", name="Dinheiro guardado").click()
    conferir(pagina, "reservas-vazias")
    pagina.get_by_role("link", name="Criar reserva").click()
    conferir(pagina, "reserva-form")
    pagina.get_by_label("Meta definida por você").fill("300")
    pagina.get_by_role("button", name="Salvar").click()
    pagina.goto("/reservas/objetivos/novo/")
    conferir(pagina, "objetivo-form")
    pagina.get_by_label("Objetivo").fill("Celular")
    pagina.get_by_label("Valor desejado").fill("900")
    pagina.get_by_label("Prazo").fill((hoje() + timedelta(days=100)).isoformat())
    pagina.get_by_role("button", name="Salvar").click()
    conferir(pagina, "objetivo")
    pagina.goto("/reservas/")
    conferir(pagina, "reservas-sugestao")
    pagina.get_by_role("button", name="Aprovar e guardar").click()
    expect(pagina.get_by_text("R$ 250,00 guardados como você aprovou.")).to_be_visible()
    pagina.goto("/")
    expect(pagina.locator(".livre .numero")).to_have_text("R$ 250,00")
    conferir(pagina, "inicio-com-reserva")
    pagina.goto("/investimentos/novo/")
    conferir(pagina, "investimento-form")
    pagina.get_by_label("Nome").fill("Caixinha")
    pagina.get_by_label("Faz parte de qual").select_option(index=1)
    pagina.get_by_label("Sim. Saiu do saldo agora").check()
    pagina.get_by_label("Valor", exact=True).fill("100")
    pagina.get_by_role("button", name="Cadastrar").click()
    conferir(pagina, "investimentos")
    pagina.goto("/")
    expect(pagina.locator(".livre .numero")).to_have_text("R$ 250,00")  # nada em dobro
    pagina.goto("/investimentos/")
    pagina.get_by_role("link", name="Caixinha", exact=True).click()
    conferir(pagina, "investimento")
    pagina.get_by_role("link", name="Aplicar mais").click()
    pagina.get_by_label("Valor aplicado").fill("5000")
    pagina.get_by_role("button", name="Gravar").click()
    expect(pagina.get_by_label("Já fiz essa transferência")).to_be_visible()
    conferir(pagina, "aplicar-acima")
    pagina.get_by_role("link", name="Voltar").click()
    pagina.get_by_role("link", name="Resgatar").click()
    conferir(pagina, "resgatar")
    pagina.get_by_label("Valor resgatado").fill("40")
    pagina.get_by_label("Para que você vai usar").fill("Remédio")
    pagina.get_by_role("button", name="Gravar").click()
    expect(pagina.locator(".conta .total")).to_contain_text("R$ 60,00")


def test_cenario_9_na_tela(pagina):
    comecar(pagina)
    ana = Usuario.objects.get()
    conta = lancar(ana, 20_000, descricao="Conta de luz")
    pagar(ana, conta, 17_500, quitar=True)
    pagina.goto("/sobras/")
    conferir(pagina, "sobras")
    pagina.get_by_role("link", name="Destinar a economia de Conta de luz").click()
    pagina.get_by_label("Despesas futuras").check()
    conferir(pagina, "sobra-destinar")
    pagina.get_by_role("button", name="Aprovar destino").click()
    expect(pagina.get_by_text("R$ 25,00 para Despesas futuras")).to_be_visible()
    expect(pagina.get_by_role("link", name="Destinar a economia")).to_have_count(0)
    dados = {c: getattr(conta, c) for c in despesas.CAMPOS} | {"previsto": 18_000}
    despesas.editar(ana, conta.pk, dados, IP)
    pagina.reload()
    conferir(pagina, "sobra-corrigida")
    pagina.get_by_role("link", name="Devolver a diferença").click()
    pagina.get_by_role("button", name="Devolver a diferença").click()
    expect(pagina.get_by_text("a mais.")).to_have_count(0)


def test_valores_grandes_e_orcamento_comprometido(pagina):
    comecar(pagina, "1.123.456,78")
    ana = Usuario.objects.get()
    r = reserva(ana, meta=900_000_000)
    guardar(ana, r, 60_000_000)
    guardar(ana, objetivo(ana, "Entrada do apartamento na praia", 98_765_432), 9_000_000)
    investir(ana, 123_456_789, existia=True, cofre=r, nome="Tesouro reserva de longo prazo")
    lancar(ana, 90_000_000, descricao="Reforma")
    pagina.goto("/reservas/")
    expect(pagina.get_by_text("Seu orçamento está comprometido")).to_be_visible()
    conferir(pagina, "reservas-comprometido")
    pagina.goto(f"/reservas/{r.pk}/")
    conferir(pagina, "reserva-grande")
    telas = (("/planejamento/", "planejamento-reservas"), ("/investimentos/", "inv-grande"),
                      ("/alertas/", "alertas-reservas"))  # fmt: skip
    for url, nome in telas:
        pagina.goto(url)
        conferir(pagina, nome)
