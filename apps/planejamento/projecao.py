"""Fluxo de caixa projetado a partir do que já está cadastrado. Nada é gravado."""

from dataclasses import dataclass
from datetime import date

from apps.nucleo.tempo import hoje
from apps.planejamento.consultas import projetadas


@dataclass(frozen=True)
class Passo:
    data: date
    descricao: str
    entrada: int
    saida: int
    saldo: int  # se as receitas previstas entrarem
    garantido: int  # sem contar receita prevista


def projetar(resumo: dict, ate: date) -> list[Passo]:
    """O atrasado conta hoje. No mesmo dia, as saídas vêm antes das entradas."""
    usuario, dia = resumo["config"].usuario, hoje()
    eventos = [
        (max(dia, d.vencimento), 0, d.descricao, d.restante)
        for d in resumo["abertas"]
        if d.vencimento <= ate
    ]
    eventos += [
        (max(dia, e.fatura.vencimento), 0, f"Fatura {e.fatura.cartao}", e.restante)
        for e in resumo["todas_faturas"]
        if e.fatura.vencimento <= ate
    ]
    eventos += [
        (data, 0, f"{descricao} (conta que se repete)", valor)
        for data, descricao, valor in projetadas(usuario, dia, ate)
    ]
    eventos += [
        (max(dia, r.data_prevista), 1, f"{r.descricao} (previsto)", r.restante)
        for r in resumo["a_receber"]
        if r.data_prevista <= ate
    ]
    saldo = garantido = resumo["livre"].saldo
    passos = []
    for data, e_entrada, descricao, valor in sorted(eventos):
        entrada, saida = (valor, 0) if e_entrada else (0, valor)
        saldo += entrada - saida
        garantido -= saida
        passos.append(Passo(data, descricao, entrada, saida, saldo, garantido))
    return passos
