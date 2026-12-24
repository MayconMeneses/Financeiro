"""Extrato das faturas. Cada soma é uma consulta própria: juntá-las multiplicaria linhas."""

from dataclasses import dataclass
from datetime import date
from itertools import groupby

from django.db.models import BigIntegerField, OuterRef, Subquery, Sum
from django.db.models.functions import Coalesce

from apps.cartoes.models import Ajuste, Cartao, Compra, Fatura, PagamentoFatura, Parcela
from apps.dominio.datas import somar_meses
from apps.dominio.faturas import (
    SituacaoFatura,
    competencia_da_compra,
    encadear,
    situacao_fatura,
)
from apps.nucleo.tempo import hoje

ABERTAS = (SituacaoFatura.ABERTA, SituacaoFatura.FUTURA)


@dataclass(frozen=True)
class Extrato:
    fatura: Fatura
    total: int
    pago: int
    credito: int
    restante: int
    excedente: int
    situacao: SituacaoFatura
    exigivel: bool  # fechada ou atual: já desconta do dinheiro livre

    @property
    def aberta(self) -> bool:
        return self.situacao in ABERTAS

    @property
    def quitada(self) -> bool:
        return self.situacao == SituacaoFatura.PAGA or (self.restante == 0 and self.pago > 0)


def _soma(consulta):
    por_fatura = consulta.filter(fatura=OuterRef("pk")).order_by().values("fatura")
    total = Subquery(por_fatura.annotate(s=Sum("valor")).values("s"))
    return Coalesce(total, 0, output_field=BigIntegerField())


def parcelas_ativas():
    return Parcela.objects.filter(antecipacao=None, compra__cancelada_em=None)


def competencia_atual(cartao: Cartao, fechamentos: dict[date, date], dia: date) -> date:
    """Pula faturas que já fecharam com as datas antigas, se o cartão mudou de dia."""
    competencia = competencia_da_compra(dia, cartao.dia_fechamento)
    while (fechou := fechamentos.get(competencia)) and fechou <= dia:
        competencia = somar_meses(competencia, 1)
    return competencia


def extratos(usuario, cartao: Cartao | None = None) -> list[Extrato]:
    faturas = Fatura.objects.do_usuario(usuario).select_related("cartao")
    if cartao:
        faturas = faturas.filter(cartao=cartao)
    faturas = faturas.annotate(
        em_parcelas=_soma(parcelas_ativas()),
        em_ajustes=_soma(Ajuste.objects.filter(removido_em=None)),
        em_pagamentos=_soma(PagamentoFatura.objects.filter(estornado=False)),
    ).order_by("cartao__nome", "cartao", "competencia")
    saida, dia = [], hoje()
    for _, grupo in groupby(faturas, key=lambda f: f.cartao_id):
        lista = list(grupo)
        atual = competencia_atual(
            lista[0].cartao, {f.competencia: f.fechamento for f in lista}, dia
        )
        valores = [(f.em_parcelas + f.em_ajustes, f.em_pagamentos) for f in lista]
        for f, (total, pago), e in zip(lista, valores, encadear(valores), strict=True):
            situacao = situacao_fatura(
                atual=f.competencia <= atual,
                fechamento=f.fechamento,
                vencimento=f.vencimento,
                hoje=dia,
                total=total,
                pago=pago,
                restante=e.restante,
            )
            saida.append(
                Extrato(
                    f,
                    total,
                    pago,
                    e.credito,
                    e.restante,
                    e.excedente,
                    situacao,
                    exigivel=f.competencia <= atual,
                )  # fmt: skip
            )
    return saida


def extrato_de(fatura: Fatura) -> Extrato:
    return next(e for e in extratos(fatura.usuario, fatura.cartao) if e.fatura.pk == fatura.pk)


def por_mes(lista: list[Extrato]) -> list[tuple[date, int]]:
    """Compromisso por mês de vencimento. O que venceu conta no mês atual."""
    meses: dict[date, int] = {}
    inicio = hoje().replace(day=1)
    for e in lista:
        if e.restante:
            mes = max(inicio, e.fatura.vencimento.replace(day=1))
            meses[mes] = meses.get(mes, 0) + e.restante
    return sorted(meses.items())


@dataclass(frozen=True)
class Parcelamento:
    compra: Compra
    pendentes: list[Parcela]
    pagas: int
    antecipadas: int
    pago: int

    @property
    def pendente(self) -> int:
        return sum(p.valor for p in self.pendentes)

    @property
    def termino(self) -> date | None:
        return self.pendentes[-1].fatura.vencimento if self.pendentes else None

    @property
    def proxima(self) -> Parcela | None:
        return self.pendentes[0] if self.pendentes else None


def parcelamentos(usuario, lista: list[Extrato], **filtros) -> list[Parcelamento]:
    quitadas = {e.fatura.pk for e in lista if e.quitada}
    compras = Compra.objects.do_usuario(usuario).filter(cancelada_em=None, **filtros)
    compras = compras.select_related("cartao", "categoria__pai").prefetch_related(
        "parcelas__fatura"
    )
    saida = []
    for compra in compras:
        todas = list(compra.parcelas.all())
        ativas = [p for p in todas if p.antecipacao_id is None]
        pendentes = [p for p in ativas if p.fatura_id not in quitadas]
        pagas = compra.pagas_antes + len(ativas) - len(pendentes)
        pago = sum(p.valor for p in ativas if p.fatura_id in quitadas)
        if todas:  # as pagas antes do sistema usam o valor de parcela informado
            pago += compra.pagas_antes * todas[0].valor
        saida.append(Parcelamento(compra, pendentes, pagas, len(todas) - len(ativas), pago))
    return saida
