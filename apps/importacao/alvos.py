"""Contas, receitas e faturas em aberto, que podem receber a baixa de uma linha."""

from dataclasses import dataclass
from datetime import date

from apps.cartoes.consultas import extratos
from apps.despesas.models import Despesa
from apps.receitas.models import Receita


@dataclass(frozen=True)
class Alvo:
    pk: int
    nome: str
    data: date
    restante: int


@dataclass(frozen=True)
class Abertos:
    despesas: list[Alvo]
    receitas: list[Alvo]
    faturas: list[Alvo]


def abertos(usuario) -> Abertos:
    despesas = Despesa.objects.do_usuario(usuario).filter(cancelada_em=None, quitada=False)
    receitas = Receita.objects.do_usuario(usuario).filter(cancelada_em=None, encerrada=False)
    return Abertos(
        [
            Alvo(d.pk, d.descricao, d.vencimento, d.restante)
            for d in despesas.com_total()
            if d.restante
        ],
        [
            Alvo(r.pk, r.descricao, r.data_prevista, r.restante)
            for r in receitas.com_total()
            if r.restante
        ],
        [
            Alvo(e.fatura.pk, f"Fatura {e.fatura.cartao.nome}", e.fatura.vencimento, e.restante)
            for e in extratos(usuario)
            if e.restante
        ],
    )
