"""Em qual fatura a compra cairia, sem criar nada. Serve à prévia."""

from datetime import date

from apps.cartoes.consultas import competencia_atual, extratos
from apps.cartoes.models import Cartao
from apps.dominio.faturas import datas_da_fatura
from apps.nucleo.tempo import hoje

VENCIDA = "É de uma fatura que já venceu. O sistema só recebe compras das faturas atuais."
QUITADA = "É de uma fatura já paga. Para incluir, estorne antes o pagamento dela."


def _vencimento(cartao: Cartao, data: date) -> tuple[date, date]:
    existentes = {c: (f, v) for c, f, v in cartao.faturas.values_list(
        "competencia", "fechamento", "vencimento"
    )}  # fmt: skip
    competencia = competencia_atual(cartao, {c: f for c, (f, _) in existentes.items()}, data)
    datas = existentes.get(competencia) or datas_da_fatura(
        competencia, cartao.dia_fechamento, cartao.dia_vencimento
    )
    return competencia, datas[1]


def recusa_por_vencimento(cartao: Cartao, data: date) -> str:
    return VENCIDA if _vencimento(cartao, data)[1] < hoje() else ""


def recusas(usuario, cartao: Cartao, datas: set[date]) -> dict[date, str]:
    """Data da compra → motivo para não entrar em nenhuma fatura."""
    pagas = {
        e.fatura.competencia
        for e in extratos(usuario, cartao)
        if e.quitada and e.fatura.fechamento <= hoje()
    }
    saida = {}
    for data in datas:
        competencia, vencimento = _vencimento(cartao, data)
        if vencimento < hoje():
            saida[data] = VENCIDA
        elif competencia in pagas:
            saida[data] = QUITADA
    return saida
