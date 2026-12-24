"""Visão até o próximo recebimento, visão do mês e insuficiência. Só leitura."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date

from django.urls import reverse

from apps.cartoes.consultas import extratos
from apps.cartoes.models import Antecipacao
from apps.despesas.models import Despesa
from apps.dominio.datas import limites_do_mes, ocorrencias
from apps.dominio.faturas import competencia_da_compra, datas_da_fatura
from apps.familia.models import Reembolso
from apps.investimentos.models import EventoInvestimento, Investimento
from apps.nucleo.tempo import hoje
from apps.orcamento.consultas import essencial
from apps.receitas.models import Receita
from apps.recorrencias.models import Recorrencia
from apps.reservas.consultas import guardados


@dataclass(frozen=True)
class Evento:
    data: date
    descricao: str
    valor: int
    url: str = ""
    saldo: int = 0  # saldo previsto depois do evento


def fluxo(resumo: dict) -> list[Evento]:
    """Saídas até o próximo recebimento, com o saldo previsto a cada passo."""
    dia, limite = hoje(), resumo["limite"]
    saidas = [
        (max(dia, d.vencimento), d.descricao, d.restante, reverse("despesas:detalhe", args=[d.pk]))
        for d in resumo["contas"]
    ]
    saidas += [
        (
            max(dia, e.fatura.vencimento),
            f"Fatura {e.fatura.cartao}",
            e.restante,
            reverse("cartoes:fatura", args=[e.fatura.pk]),
        )
        for e in resumo["todas_faturas"]
        if e.fatura.vencimento <= limite
    ]
    saldo, passos = resumo["livre"].saldo, []
    for data, descricao, valor, url in sorted(saidas):
        saldo -= valor
        passos.append(Evento(data, descricao, valor, url, saldo))
    return passos


def ate_o_recebimento(resumo: dict) -> dict:
    passos = fluxo(resumo)
    essenciais = resumo["livre"].orcamento_essencial
    saldo = (passos[-1].saldo if passos else resumo["livre"].saldo) - essenciais
    entradas = [r for r in resumo["a_receber"] if r.data_prevista == resumo["limite"]]
    return {
        "passos": passos,
        "previsao": saldo,
        "entrada": sum(r.restante for r in entradas) if resumo["por_recebimento"] else 0,
        "primeiro_negativo": next((p for p in passos if p.saldo < 0), None),
    }


@dataclass(frozen=True)
class Sugestao:
    texto: str
    valor: int
    deficit_depois: int
    url: str


def insuficiencia(resumo: dict) -> dict | None:
    """Mostra o que pesa e o efeito de cada alternativa. Nunca altera uma conta."""
    deficit = -resumo["livre"].total
    if deficit <= 0:
        return None
    dia = hoje()
    contas = sorted(resumo["contas"], key=lambda d: -d.restante)
    primeiro = [d for d in contas if essencial(d.categoria) or d.vencimento < dia]
    adiaveis = [d for d in contas if d not in primeiro]
    limite = f"{resumo['limite']:%d/%m}"
    sugestoes = [
        Sugestao(
            f"Adiar “{d.descricao}” para depois de {limite}, ou cortar esse gasto",
            d.restante,
            max(0, deficit - d.restante),
            reverse("despesas:detalhe", args=[d.pk]),
        )
        for d in adiaveis
    ]
    sugestoes += [
        Sugestao(
            f"Reduzir o que resta do orçamento de {i.categoria}",
            i.linha.a_reservar,
            max(0, deficit - i.linha.a_reservar),
            reverse("orcamento:definir", args=[i.categoria.pk]),
        )
        for i in resumo["orcamento"]
        if i.essencial and i.linha.a_reservar
    ]
    for g in guardados(resumo["config"].usuario):  # último recurso, e só se a pessoa quiser
        tela = reverse("reservas:detalhe", args=[g.cofre.pk])
        for texto, valor in (
            (f"Retirar de {g.cofre}, em último caso", g.virtual),
            (f"Resgatar o que está separado de {g.cofre}, em último caso", g.resgatavel),
        ):
            if valor > 0:
                sugestoes.append(Sugestao(texto, valor, max(0, deficit - valor), tela))
    avulsos = Investimento.objects.do_usuario(resumo["config"].usuario).filter(
        cofre=None, encerrado_em=None, liquidez=Investimento.Liquidez.IMEDIATA
    )
    for i in avulsos.prefetch_related("eventos"):
        if i.saldo > 0:
            tela = reverse("investimentos:detalhe", args=[i.pk])
            sobra = max(0, deficit - i.saldo)
            sugestoes.append(Sugestao(f"Resgatar {i}, em último caso", i.saldo, sobra, tela))
    return {
        "deficit": deficit,
        "prioritarias": primeiro,
        "faturas": sorted(resumo["faturas"], key=lambda e: -e.restante),
        "sugestoes": sugestoes,
        "todas_juntas": max(0, deficit - sum(s.valor for s in sugestoes)),
    }


def projetadas(usuario, inicio: date, fim: date) -> Iterator[tuple[date, str, int]]:
    """Recorrências ainda não lançadas que caem no mês. Nada é gravado."""
    ativas = Recorrencia.objects.do_usuario(usuario).filter(encerrada_em=None)
    for r in ativas.select_related("cartao"):
        ate = min(fim, r.termina_em or fim)
        datas = ocorrencias(
            r.primeira, r.frequencia, ate, depois_de=r.gerado_ate, dias=r.intervalo_dias or 0
        )
        for data in datas:
            paga_em = data
            if cartao := r.cartao:
                competencia = competencia_da_compra(data, cartao.dia_fechamento)
                paga_em = datas_da_fatura(
                    competencia, cartao.dia_fechamento, cartao.dia_vencimento
                )[1]
            if inicio <= paga_em <= fim:
                yield paga_em, r.descricao, r.valor


def visao_do_mes(usuario, mes: date) -> dict:
    """Mês civil pela data de vencimento. Compras no cartão aparecem só dentro da fatura."""
    inicio, fim = limites_do_mes(mes)
    receitas = Receita.objects.do_usuario(usuario).com_total()
    receitas = list(receitas.filter(cancelada_em=None, data_prevista__range=(inicio, fim)))
    despesas = Despesa.objects.do_usuario(usuario).com_total()
    despesas = list(despesas.filter(cancelada_em=None, vencimento__range=(inicio, fim)))
    faturas = [
        e
        for e in extratos(usuario)
        if inicio <= e.fatura.vencimento <= fim and (e.restante or e.pago)
    ]
    futuras = sorted(projetadas(usuario, inicio, fim))
    antecipacoes = Antecipacao.objects.do_usuario(usuario).filter(
        desfeita_em=None, movimento__isnull=False, data__range=(inicio, fim)
    )
    antecipacoes = list(antecipacoes.select_related("compra"))
    reembolsos = Reembolso.objects.do_usuario(usuario)
    reembolsos = reembolsos.filter(estornado=False, data__range=(inicio, fim))
    reembolsado = sum(reembolsos.values_list("valor", flat=True))
    recebido = sum(r.realizado for r in receitas)
    pago = sum(d.realizado for d in despesas) + sum(e.pago for e in faturas)
    pago += sum(a.valor for a in antecipacoes)
    a_receber = sum(r.restante for r in receitas)
    a_pagar = sum(d.restante for d in despesas) + sum(e.restante for e in faturas)
    a_pagar += sum(valor for _, _, valor in futuras)
    return {
        "receitas": receitas,
        "despesas": despesas,
        "faturas": faturas,
        "projetadas": futuras,
        "antecipacoes": antecipacoes,
        "reembolsado": reembolsado,
        "separados": EventoInvestimento.objects.do_usuario(usuario)
        .filter(estornado=False, movimento__isnull=False, data__range=(inicio, fim))
        .select_related("investimento", "movimento"),
        "recebido": recebido,
        "a_receber": a_receber,
        "pago": pago,
        "a_pagar": a_pagar,
        "resultado": recebido + reembolsado + a_receber - pago - a_pagar,
    }
