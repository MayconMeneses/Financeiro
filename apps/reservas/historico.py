"""Quanto estava guardado no fim de cada mês. Só leitura."""

from dataclasses import dataclass
from datetime import date

from apps.dominio.datas import limites_do_mes, somar_meses
from apps.investimentos.models import EventoInvestimento
from apps.reservas.models import Alocacao, Cofre


@dataclass(frozen=True)
class MesGuardado:
    mes: date
    reserva: int
    objetivos: int
    outros: int  # investimentos sem finalidade

    @property
    def total(self) -> int:
        return self.reserva + self.objetivos + self.outros


def guardado_por_mes(usuario, primeiro: date, ultimo: date) -> list[MesGuardado]:
    """Começa no mês do primeiro registro. Inclui o que está no saldo e o que saiu dele."""
    registros = [
        *Alocacao.objects.do_usuario(usuario).values_list("data", "valor", "cofre__tipo"),
        *EventoInvestimento.objects.do_usuario(usuario)
        .filter(estornado=False)
        .values_list("data", "valor", "investimento__cofre__tipo"),
    ]
    if not registros:
        return []
    mes = max(primeiro, min(data for data, _, _ in registros)).replace(day=1)
    saida = []
    while mes <= ultimo:
        fim = limites_do_mes(mes)[1]
        somas = {Cofre.Tipo.RESERVA.value: 0, "": 0, None: 0}
        for data, valor, tipo in registros:
            if data <= fim:
                chave = tipo if tipo in (Cofre.Tipo.RESERVA, None) else ""
                somas[chave] += valor
        saida.append(MesGuardado(mes, somas[Cofre.Tipo.RESERVA.value], somas[""], somas[None]))
        mes = somar_meses(mes, 1)
    return saida
