"""Indicadores e gráficos da tela inicial. Os números vêm das mesmas fontes dos relatórios."""

from datetime import date

from apps.dominio.datas import somar_meses
from apps.graficos.barras import Barra, barras
from apps.graficos.base import Grafico
from apps.graficos.colunas import Serie, colunas
from apps.nucleo.tempo import hoje
from apps.orcamento.consultas import Item, montar, total_gasto
from apps.orcamento.gastos import NO_CARTAO, Fato, fatos
from apps.relatorios.base import nome_do_mes
from apps.relatorios.catalogo import RELATORIOS
from apps.relatorios.fontes.gastos import meses_entre
from apps.relatorios.graficos import grafico_do
from apps.reservas.consultas import guardados
from apps.reservas.models import Cofre
from apps.sobras.consultas import sobras

MESES = 6
MAIORES = 8


def compor(usuario, resumo: dict) -> dict:
    """Recebe o resumo já calculado, para a tela não refazer a conta do dinheiro livre."""
    atual = hoje().replace(day=1)
    periodo = {"de": somar_meses(atual, 1 - MESES), "ate": atual}
    lista = fatos(usuario, periodo["de"], atual)
    finalidades = guardados(usuario)
    objetivos = [g for g in finalidades if g.cofre.tipo != Cofre.Tipo.RESERVA]
    economias = [
        s for s in sobras(usuario) if s.economia and s.despesa.vencimento.replace(day=1) == atual
    ]
    futuros = [r for r in resumo["a_receber"] if r.data_prevista >= hoje()]
    por_vencimento = sorted(resumo["todas_faturas"], key=lambda e: e.fatura.vencimento)
    principais, outros = _graficos(usuario, periodo, resumo["orcamento"], lista)
    return {
        "gasto_no_mes": total_gasto(resumo["orcamento"]),
        "em_cartoes": sum(e.restante for e in resumo["todas_faturas"]),
        "reserva_total": sum(g.total for g in finalidades) - sum(g.total for g in objetivos),
        "objetivos_total": sum(g.total for g in objetivos),
        "objetivos": [g for g in objetivos if g.meta and g.restante][:3],
        "estourados": [i for i in resumo["orcamento"] if i.linha.excesso],
        "economias": economias[:3],
        "economia_no_mes": sum(s.economia for s in economias),
        "proximo_recebimento": min(futuros, key=lambda r: r.data_prevista, default=None),
        "proxima_fatura": por_vencimento[0] if por_vencimento else None,
        "graficos": principais,
        "mais_graficos": outros,
    }


def _graficos(usuario, periodo: dict, itens: list[Item], lista: list[Fato]):
    def do_relatorio(nome: str, **filtros) -> Grafico | None:
        return grafico_do(nome, RELATORIOS[nome].montar(usuario, periodo | filtros))

    atual = periodo["ate"]
    principais = [
        do_relatorio("receitas-e-despesas"),
        do_relatorio("categorias", de=atual),
    ]
    outros = [
        do_relatorio("saldo"),
        do_relatorio("reserva"),
        _cartoes(periodo, lista),
        _comparar(usuario, atual, itens, lista),
    ]
    return [g for g in principais if g], [g for g in outros if g]


def _cartoes(periodo: dict, lista: list[Fato]) -> Grafico | None:
    meses = {mes: 0 for mes in meses_entre(periodo["de"], periodo["ate"])}
    for fato in lista:
        if fato.forma == NO_CARTAO:
            meses[fato.mes] += fato.valor
    if not any(meses.values()):
        return None
    serie = Serie("Gastos no cartão", list(meses.values()), "serie-2")
    grafico = colunas("Gastos no cartão por mês", [nome_do_mes(m) for m in meses], [serie])
    grafico.nota = "Cada parcela conta no mês dela, a partir da compra."
    return grafico


def _comparar(usuario, atual: date, itens: list[Item], lista: list[Fato]) -> Grafico | None:
    anterior = somar_meses(atual, -1)
    antes = montar(usuario, anterior, [f for f in lista if f.mes == anterior])
    pares: dict[int, list] = {}
    for posicao, grupo in ((1, itens), (2, antes)):
        for i in grupo:
            par = pares.setdefault(i.categoria.pk, [str(i.categoria), 0, 0])
            par[posicao] = i.linha.gasto.usado
    maiores = sorted((p for p in pares.values() if p[1] or p[2]), key=lambda p: -max(p[1:]))
    if not maiores:
        return None
    barras_ = [Barra(nome, agora, anterior=ja) for nome, agora, ja in maiores[:MAIORES]]
    grafico = barras(
        f"{nome_do_mes(atual)} comparado com {nome_do_mes(anterior)}", barras_,
        nomes=("Este mês", "Mês anterior"),
    )  # fmt: skip
    grafico.legenda = [("serie-1", "Este mês"), ("antes", "Mês anterior")]
    grafico.nota = "O mês atual ainda não terminou."
    return grafico
