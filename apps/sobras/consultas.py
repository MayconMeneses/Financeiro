"""Economias de contas quitadas. Calculadas na hora, para acompanhar a despesa."""

from dataclasses import dataclass

from apps.despesas.models import Despesa
from apps.sobras.models import Destinacao


@dataclass(frozen=True)
class Sobra:
    despesa: Despesa
    destinacao: Destinacao | None

    @property
    def economia(self) -> int:
        return self.despesa.economia

    @property
    def excedente(self) -> int:
        return max(0, self.destinacao.valor - self.economia) if self.destinacao else 0


def sobras(usuario) -> list[Sobra]:
    ativas = {
        d.despesa_id: d
        for d in Destinacao.objects.do_usuario(usuario)
        .filter(desfeita_em=None)
        .select_related("alocacao__cofre", "evento__investimento")
    }
    contas = Despesa.objects.do_usuario(usuario).com_total()
    contas = contas.filter(quitada=True) | contas.filter(pk__in=ativas)
    todas = [Sobra(d, ativas.get(d.pk)) for d in contas.order_by("-vencimento", "-id")]
    return [s for s in todas if s.economia or s.destinacao]
