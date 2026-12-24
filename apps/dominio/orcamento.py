"""Regras do orçamento por categoria."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Versao:
    mes: date
    valor: int | None  # None: a categoria deixou de ter orçamento
    so_este_mes: bool = False


def vigente(versoes: Sequence[Versao], mes: date) -> int | None:
    """A última definida no próprio mês; senão, a mais recente que vale dali em diante."""
    no_mes = [v for v in versoes if v.mes == mes]
    if no_mes:
        return no_mes[-1].valor
    anteriores = [v for v in versoes if v.mes < mes and not v.so_este_mes]
    return (
        max(enumerate(anteriores), key=lambda i: (i[1].mes, i[0]))[1].valor if anteriores else None
    )


@dataclass
class Gasto:
    """Só a parte do usuário."""

    gasto: int = 0  # já pago ou comprado no cartão
    lancado: int = 0  # conta do mês ainda em aberto
    economia: int = 0  # diferença de conta quitada por menos

    def somar(self, outro: Gasto) -> None:
        self.gasto += outro.gasto
        self.lancado += outro.lancado
        self.economia += outro.economia

    @property
    def usado(self) -> int:
        return max(0, self.gasto + self.lancado)


def minha_parte(realizado: int, em_aberto: int, dos_outros: int, economia: int = 0) -> Gasto:
    total = max(0, realizado + em_aberto - dos_outros)
    gasto = min(realizado, total)
    return Gasto(gasto, total - gasto, economia)


@dataclass(frozen=True)
class Linha:
    orcado: int | None
    gasto: Gasto

    @property
    def restante(self) -> int:
        return max(0, (self.orcado or 0) - self.gasto.usado)

    @property
    def excesso(self) -> int:
        return 0 if self.orcado is None else max(0, self.gasto.usado - self.orcado)

    @property
    def a_reservar(self) -> int:
        """Economia de conta quitada é liberada: não continua presa ao orçamento."""
        return max(0, self.restante - self.gasto.economia)

    @property
    def percentual(self) -> int:
        if not self.orcado:
            return 100 if self.gasto.usado else 0
        return self.gasto.usado * 100 // self.orcado


def remanejar(excesso: int, folgas: Sequence[tuple[int, int]]) -> list[tuple[int, int]]:
    """Tira das maiores folgas até cobrir o excesso. Devolve (categoria, corte)."""
    cortes = []
    for categoria, folga in sorted(folgas, key=lambda f: (-f[1], f[0])):
        corte = min(excesso, folga)
        if corte > 0:
            cortes.append((categoria, corte))
            excesso -= corte
    return cortes
