"""Fonte única de "gasto do mês": orçamento, painel e relatórios leem daqui.

Regra C: conta entra no mês do vencimento e compra no cartão entra uma parcela por mês, a partir
do mês da compra. Vale só a parte do usuário. Pagar a fatura não é gasto de novo.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date

from django.db.models import Q

from apps.cartoes.models import Ajuste, Cartao, Compra
from apps.categorias.models import Categoria
from apps.despesas.models import Despesa
from apps.dominio.datas import limites_do_mes, somar_meses
from apps.dominio.faturas import dividir
from apps.dominio.orcamento import Gasto, minha_parte

NO_CARTAO = "credito"


@dataclass(frozen=True)
class Fato:
    mes: date
    data: date
    descricao: str
    categoria: Categoria
    gasto: Gasto
    forma: str
    responsabilidade: str
    situacao: str
    tipo: str = ""  # compra no cartão não tem tipo
    cartao: Cartao | None = None
    alvo: tuple[str, int] | None = None  # rota e registro, para o link

    @property
    def valor(self) -> int:
        return self.gasto.gasto + self.gasto.lancado


def fatos(usuario, primeiro: date, ultimo: date) -> list[Fato]:
    """Tudo o que conta como gasto entre dois meses, inclusive."""
    inicio, fim = primeiro.replace(day=1), limites_do_mes(ultimo)[1]
    lista = [*_contas(usuario, inicio, fim), *_compras(usuario, inicio, fim)]
    return sorted([*lista, *_estornos(usuario, inicio, fim)], key=lambda f: (f.data, f.descricao))


def _contas(usuario, inicio: date, fim: date) -> Iterator[Fato]:
    contas = Despesa.objects.do_usuario(usuario).com_total().prefetch_related("divisoes")
    for d in contas.filter(cancelada_em=None, vencimento__range=(inicio, fim)):
        dos_outros = sum(p.valor for p in d.divisoes.all() if p.quem_pagou == "eu")
        gasto = minha_parte(d.realizado, d.restante, dos_outros, d.economia)
        yield Fato(
            mes=d.vencimento.replace(day=1), data=d.vencimento, descricao=d.descricao,
            categoria=d.categoria, gasto=gasto,
            forma=d.forma, responsabilidade=d.responsabilidade, situacao=d.situacao, tipo=d.tipo,
            alvo=("despesas:detalhe", d.pk),
        )  # fmt: skip


def _compras(usuario, inicio: date, fim: date) -> Iterator[Fato]:
    """A parcela antecipada mantém o mês, com o valor pago."""
    compras = Compra.objects.do_usuario(usuario).filter(cancelada_em=None)
    compras = compras.filter(Q(data=None) | Q(data__lte=fim))
    compras = compras.select_related("categoria__pai", "cartao").prefetch_related(
        "parcelas__fatura", "parcelas__antecipacao", "divisoes"
    )
    for compra in compras:
        dos_outros = sum(p.valor for p in compra.divisoes.all())
        partes = dividir(dos_outros, compra.parcelas_total)
        for p in compra.parcelas.all():
            mes = p.fatura.competencia
            if compra.data:
                mes = somar_meses(compra.data.replace(day=1), p.numero - 1)
            if not inicio <= mes <= fim:
                continue
            valor = p.valor
            if a := p.antecipacao:
                valor = dividir(a.valor, len(a.numeros))[sorted(a.numeros).index(p.numero)]
            nome = compra.descricao
            if compra.parcelas_total > 1:
                nome = f"{nome} ({p.numero}/{compra.parcelas_total})"
            yield Fato(
                mes=mes, data=somar_meses(compra.data, p.numero - 1) if compra.data else mes,
                descricao=nome, categoria=compra.categoria,
                gasto=minha_parte(valor, 0, partes[p.numero - 1]), forma=NO_CARTAO,
                responsabilidade=compra.responsabilidade,
                situacao="antecipada" if p.antecipacao_id else "no_cartao",
                cartao=compra.cartao, alvo=("cartoes:compra", compra.pk),
            )  # fmt: skip


def _estornos(usuario, inicio: date, fim: date) -> Iterator[Fato]:
    creditos = Ajuste.objects.do_usuario(usuario).filter(
        removido_em=None, compra__cancelada_em=None, compra__isnull=False,
        data__range=(inicio, fim),
    )  # fmt: skip
    for credito in creditos.select_related("compra__categoria__pai", "compra__cartao"):
        compra = credito.compra
        yield Fato(
            mes=credito.data.replace(day=1), data=credito.data,
            descricao=f"Estorno de {compra.descricao}", categoria=compra.categoria,
            gasto=Gasto(gasto=credito.valor), forma=NO_CARTAO,
            responsabilidade=compra.responsabilidade, situacao="estornada", cartao=compra.cartao,
            alvo=("cartoes:compra", compra.pk),
        )  # fmt: skip
