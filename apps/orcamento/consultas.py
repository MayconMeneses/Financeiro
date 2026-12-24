"""Gasto por categoria no mês (regra C) e quadro do orçamento."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from apps.categorias.models import Categoria
from apps.dominio.orcamento import Gasto, Linha, Versao, vigente
from apps.orcamento.gastos import Fato, fatos
from apps.orcamento.models import OrcamentoVersao


@dataclass(frozen=True)
class Item:
    categoria: Categoria
    linha: Linha

    @property
    def essencial(self) -> bool:
        return essencial(self.categoria)


def essencial(categoria: Categoria) -> bool:
    return categoria.essencial or bool(categoria.pai and categoria.pai.essencial)


def vigentes(usuario, mes: date) -> dict[int, int]:
    versoes = defaultdict(list)
    for v in OrcamentoVersao.objects.do_usuario(usuario).filter(mes__lte=mes):
        versoes[v.categoria_id].append(Versao(v.mes, v.valor, v.so_este_mes))
    atuais = {categoria: vigente(lista, mes) for categoria, lista in versoes.items()}
    return {categoria: valor for categoria, valor in atuais.items() if valor is not None}


def quadro(usuario, dia: date) -> list[Item]:
    mes = dia.replace(day=1)
    return montar(usuario, mes, fatos(usuario, mes, mes))


def montar(usuario, mes: date, do_mes: Iterable[Fato]) -> list[Item]:
    """Cada gasto conta uma vez: na categoria com orçamento, senão na categoria-mãe."""
    orcados = vigentes(usuario, mes)
    categorias = Categoria.objects.do_usuario(usuario).select_related("pai").in_bulk(orcados)
    somas: dict[int, Gasto] = {pk: Gasto() for pk in categorias}
    for fato in do_mes:
        categoria = fato.categoria
        alvo = categoria if categoria.pk in orcados else (categoria.pai or categoria)
        categorias.setdefault(alvo.pk, alvo)
        somas.setdefault(alvo.pk, Gasto()).somar(fato.gasto)
    itens = [Item(c, Linha(orcados.get(pk), somas[pk])) for pk, c in categorias.items()]
    return sorted(itens, key=lambda i: (i.linha.orcado is None, str(i.categoria).casefold()))


def total_gasto(itens: Iterable[Item]) -> int:
    """Gastos do mês: a mesma soma das linhas que a tela do orçamento mostra."""
    return sum(i.linha.gasto.usado for i in itens)


def reserva_do_mes(usuario, dia: date) -> int:
    """Orçamento essencial de um mês que ainda não começou. Só informativo."""
    itens = quadro(usuario, dia)
    return sum(i.linha.a_reservar for i in itens if i.essencial)
