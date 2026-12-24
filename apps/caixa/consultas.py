"""Histórico do saldo, mês a mês. Só leitura."""

from dataclasses import dataclass
from datetime import date

from apps.caixa.models import Movimento
from apps.caixa.servicos import configuracao
from apps.dominio.datas import limites_do_mes, somar_meses


@dataclass(frozen=True)
class MesDeCaixa:
    mes: date
    entradas: int
    saidas: int
    saldo: int  # no fim do mês


def saldo_por_mes(usuario, primeiro: date, ultimo: date) -> list[MesDeCaixa]:
    """Antes do saldo inicial não há dado: o mês não aparece, em vez de aparecer como zero.

    O estorno desconta do lado que ele corrige: desfazer um pagamento não é uma entrada.
    """
    config = configuracao(usuario)
    if config is None:
        return []
    movimentos = list(
        Movimento.objects.do_usuario(usuario)
        .filter(data__gte=config.data_inicial, data__lte=limites_do_mes(ultimo)[1])
        .values_list("data", "valor", "tipo")
    )
    saida, mes = [], max(primeiro, config.data_inicial).replace(day=1)
    while mes <= ultimo:
        inicio, fim = limites_do_mes(mes)
        entradas = saidas = 0
        for data, valor, tipo in movimentos:
            if inicio <= data <= fim:
                if (valor > 0) != (tipo == Movimento.Tipo.ESTORNO):
                    entradas += valor
                else:
                    saidas -= valor
        ate_aqui = sum(valor for data, valor, _ in movimentos if data <= fim)
        saida.append(MesDeCaixa(mes, entradas, saidas, config.saldo_inicial + ate_aqui))
        mes = somar_meses(mes, 1)
    return saida
