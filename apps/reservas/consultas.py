"""Quanto está guardado, por finalidade, e o que falta. Só leitura."""

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date

from django.db.models import Sum

from apps.caixa.servicos import configuracao
from apps.dominio import reservas as regras
from apps.dominio.datas import limites_do_mes, somar_meses
from apps.investimentos.models import EventoInvestimento, Investimento
from apps.nucleo.tempo import hoje
from apps.orcamento.consultas import quadro
from apps.reservas.models import Alocacao, Cofre

DO_CAIXA = ("aplicacao", "resgate")


def reservado(usuario) -> int:
    """Total virtual: está no saldo e não é livre."""
    return Alocacao.objects.do_usuario(usuario).aggregate(t=Sum("valor"))["t"] or 0


def virtual(cofre: Cofre) -> int:
    return cofre.alocacoes.aggregate(t=Sum("valor"))["t"] or 0


def _da_sobra(usuario, desde: date, ate: date) -> Iterator[tuple[int | None, date, int]]:
    """(finalidade, data, valor) do que saiu da sobra ou voltou para ela.

    Passar de virtual para separado aparece com os dois sinais e se anula. Vale também
    para o que é anterior ao saldo inicial: um saldo informado depois já vem sem esse dinheiro.
    """
    alocacoes = Alocacao.objects.do_usuario(usuario).filter(data__range=(desde, ate))
    yield from alocacoes.values_list("cofre", "data", "valor")
    eventos = EventoInvestimento.objects.do_usuario(usuario)
    eventos = eventos.filter(estornado=False, tipo__in=DO_CAIXA, data__range=(desde, ate))
    yield from eventos.values_list("investimento__cofre", "data", "valor")


def guardado_no_mes(usuario, dia: date) -> int:
    inicio, fim = limites_do_mes(dia)
    return sum(v for _, _, v in _da_sobra(usuario, inicio, fim))


@dataclass
class Guardado:
    cofre: Cofre
    virtual: int = 0
    separado: int = 0  # caixinha, poupança ou outra conta
    investido: int = 0
    resgatavel: int = 0  # só com resgate no mesmo dia informado
    meta: int | None = None
    no_mes: int = 0
    ritmo: int | None = None
    investimentos: list[Investimento] = field(default_factory=list)

    @property
    def total(self) -> int:
        return self.virtual + self.separado + self.investido

    @property
    def restante(self) -> int:
        return max(0, (self.meta or 0) - self.total)

    @property
    def percentual(self) -> int:
        return regras.percentual(self.total, self.meta or 0)

    @property
    def por_mes(self) -> int | None:
        """Quanto o mês inteiro pede, contando o que já foi guardado nele."""
        ja = max(0, self.no_mes)
        return regras.por_mes(self.restante + ja, hoje(), self.cofre.prazo)

    @property
    def falta_no_mes(self) -> int:
        return min(self.restante, max(0, (self.por_mes or 0) - max(0, self.no_mes)))

    @property
    def previsao(self) -> date | None:
        return regras.conclusao(self.restante, self.ritmo or 0, hoje())

    @property
    def vencido(self) -> bool:
        return bool(self.cofre.prazo and self.cofre.prazo < hoje() and self.restante)


@dataclass(frozen=True)
class BaseEssencial:
    """Quanto custa um mês de despesas essenciais e de onde veio o número."""

    mensal: int | None
    origem: str = ""


def base_essencial(usuario) -> BaseEssencial:
    mes = hoje().replace(day=1)
    config = configuracao(usuario)
    comeco = config.data_inicial if config else mes
    totais: list[int] = []
    for n in range(regras.MESES_MAXIMOS, 0, -1):
        anterior = somar_meses(mes, -n)
        if not totais and comeco.day > 1 and anterior == comeco.replace(day=1):
            continue  # o uso começou no meio deste mês: ele não está completo
        itens = quadro(usuario, anterior)
        total = sum(i.linha.gasto.usado for i in itens if i.essencial)
        if total or totais:  # o histórico começa no primeiro mês com gasto
            totais.append(total)
    if (media := regras.media_essencial(totais)) is not None:
        return BaseEssencial(media, f"média dos últimos {len(totais)} meses completos")
    orcado = sum(i.linha.orcado or 0 for i in quadro(usuario, mes) if i.essencial)
    return BaseEssencial(orcado, "orçamento essencial deste mês") if orcado else BaseEssencial(None)


def guardados(usuario, base: BaseEssencial | None = None) -> list[Guardado]:
    """Finalidades ativas, com a reserva primeiro."""
    itens = {
        c.pk: Guardado(c, meta=c.meta)
        for c in Cofre.objects.do_usuario(usuario).filter(arquivado_em=None)
    }
    somas = Alocacao.objects.do_usuario(usuario).order_by().values("cofre")
    for linha in somas.annotate(total=Sum("valor")):
        if item := itens.get(linha["cofre"]):
            item.virtual = linha["total"]
    aplicacoes = Investimento.objects.do_usuario(usuario).filter(encerrado_em=None)
    for i in aplicacoes.prefetch_related("eventos"):
        if item := itens.get(i.cofre_id or 0):
            item.investimentos.append(i)
            if i.tipo in Investimento.SEPARADOS:
                item.separado += i.saldo
            else:
                item.investido += i.saldo
            if i.liquidez == Investimento.Liquidez.IMEDIATA:
                item.resgatavel += i.saldo
    _ritmos(usuario, itens)
    for item in itens.values():
        if item.cofre.tipo == Cofre.Tipo.RESERVA and item.meta is None:
            base = base or base_essencial(usuario)
            item.meta = base.mensal * item.cofre.etapa if base.mensal else None
    ordem: list[str] = list(Cofre.Tipo)
    return sorted(itens.values(), key=lambda g: ordem.index(g.cofre.tipo))


def _ritmos(usuario, itens: dict[int, Guardado]) -> None:
    """Média mensal do que foi guardado nos últimos três meses, contando o atual."""
    inicio, fim = limites_do_mes(hoje())
    primeiros: dict[int, date] = {}
    totais: dict[int, int] = {}
    for pk, data, valor in _da_sobra(usuario, somar_meses(inicio, -2), fim):
        if pk not in itens:
            continue
        totais[pk] = totais.get(pk, 0) + valor
        primeiros[pk] = min(data, primeiros.get(pk, data))
        if data >= inicio:
            itens[pk].no_mes += valor
    for pk, total in totais.items():
        itens[pk].ritmo = total // regras.meses_ate(primeiros[pk], inicio)


def fora_do_saldo(usuario) -> int:
    eventos = EventoInvestimento.objects.do_usuario(usuario).filter(estornado=False)
    return eventos.aggregate(t=Sum("valor"))["t"] or 0
