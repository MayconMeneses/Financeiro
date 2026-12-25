"""Uma conta com pelo menos um registro em cada tabela, para copiar, exportar e excluir."""

from uuid import uuid4

from django.apps import apps
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models import Model
from django.utils import timezone

from apps.alertas.servicos import configurar as configurar_alertas
from apps.assinaturas import planos, prazos, recibos
from apps.cartoes.servicos import antecipacao, faturas
from apps.central.models import SituacaoCentral
from apps.contas.servicos import gerar_codigos
from apps.despesas.models import Despesa
from apps.importacao import servicos as importacao
from apps.nucleo.tempo import hoje
from apps.orcamento.servicos import definir
from apps.planejamento.servicos import atualizar as planejar
from tests.apoio import (
    IP,
    categoria,
    destinar,
    dividir,
    guardar,
    investir,
    nova_compra,
    nova_despesa,
    nova_receita,
    objetivo,
    pagar,
    pagar_fatura,
    receber,
    reembolsar,
)

PDF = b"%PDF-1.7 comprovante ficticio"


def tabelas_com_dono() -> list[type[Model]]:
    nossos = [c for c in apps.get_app_configs() if c.name.startswith("apps.")]
    todos = [m for c in nossos for m in c.get_models()]
    return [m for m in todos if "usuario" in {c.name for c in m._meta.concrete_fields}]


def quantos(usuario) -> dict[str, int]:
    return {
        m._meta.db_table: m._default_manager.filter(usuario=usuario).count()
        for m in tabelas_com_dono()
    }


def povoar(usuario, cliente) -> None:
    planejar(usuario)
    pagamento = pagar(usuario, nova_despesa(usuario, descricao="=1+1 perigosa"), 100)
    receber(usuario, nova_receita(usuario), 100_000)
    planejar(usuario)
    arquivo = SimpleUploadedFile("recibo.pdf", PDF)
    alvo = f"despesa:{pagamento.despesa_id}"
    r = cliente.post("/comprovantes/enviar/", {"alvo": alvo, "arquivo": arquivo})
    assert r.status_code == 302
    dados = {
        "chave": uuid4(), "descricao": "Internet", "valor": "1", "categoria": categoria(usuario).pk,
        "forma": "pix", "frequencia": "mensal", "primeira": hoje(), "tipo": "fixa",
        "responsabilidade": "pessoal",
    }  # fmt: skip
    assert cliente.post("/recorrencias/nova/", dados).status_code == 302
    compra = nova_compra(usuario, 30_000, 3)
    fatura = compra.parcelas.first().fatura
    pagar_fatura(usuario, fatura, 100)
    faturas.ajustar(usuario, fatura.pk, chave=uuid4(), tipo="encargo", valor=5, descricao="", ip=IP)
    antecipacao.confirmar(
        usuario, compra.pk, chave=uuid4(), numeros=[3], valor=9_000, consultado_em=hoje(),
        data=hoje(), forma="pix", ip=IP,
    )  # fmt: skip
    divisao = dividir(usuario, Despesa.objects.get(pk=pagamento.despesa_id), 1_000)
    reembolsar(usuario, divisao, 400)
    guardar(usuario, objetivo(usuario), 1_000)
    investir(usuario, 100, existia=True)
    economia = nova_despesa(usuario, 20_000)
    pagar(usuario, economia, 17_500, quitar=True)
    destinar(usuario, economia, 2_500, "livre")
    importacao.receber(usuario, "a.csv", b"Data;Valor\n01/01/2026;1,00", None, IP)
    definir(
        usuario, categoria(usuario), mes=hoje().replace(day=1), valor=1_000, so_este_mes=False,
        ip=IP,
    )  # fmt: skip
    configurar_alertas(usuario, {"antecedencia": 5}, IP)
    gerar_codigos(usuario, IP)
    prazos.obter(usuario)
    recibos.guardar_pagamento(usuario, planos.ANUAL, {
        "id": f"77{usuario.pk}", "status": "approved", "currency_id": "BRL",
        "transaction_amount": 249.9, "date_approved": "2026-01-10T12:00:00-03:00",
    })  # fmt: skip
    SituacaoCentral.objects.create(
        usuario=usuario, situacao="active", bloqueada=False, centavos=2499, plano="financeiro",
        vence_em=timezone.now(), renova=True, recebida_em=timezone.now(),
    )  # fmt: skip
    vazias = [tabela for tabela, n in quantos(usuario).items() if not n]
    assert not vazias, f"povoar não preenche: {vazias}"
