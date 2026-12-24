"""Previsto e realizado, conta a conta."""

from apps.despesas.models import Despesa
from apps.dominio.datas import limites_do_mes
from apps.nucleo.templatetags.financas import situacao
from apps.receitas.models import Receita
from apps.relatorios.base import Coluna, Linha, Tabela, Tipo, confere, da_categoria


def previsto(usuario, filtros: dict) -> Tabela:
    periodo = (filtros["de"], limites_do_mes(filtros["ate"])[1])
    grupos = {
        "receita": Receita.objects.do_usuario(usuario)
        .com_total()
        .filter(data_prevista__range=periodo),
        "despesa": Despesa.objects.do_usuario(usuario)
        .com_total()
        .filter(vencimento__range=periodo),
    }
    linhas, totais = [], []
    for natureza, consulta in grupos.items():
        if not confere(filtros, natureza=natureza):
            continue
        soma = [0, 0, 0, 0]
        for i in consulta:
            quem = getattr(i, "responsabilidade", None)
            if not da_categoria(filtros, i.categoria) or not confere(
                filtros, situacao=i.situacao, responsabilidade=quem
            ):
                continue
            valores = _valores(i, natureza)
            if i.cancelada_em is None:
                soma = [a + b for a, b in zip(soma, valores, strict=True)]
            passou = natureza == "despesa" and valores[3] > 0
            linhas.append(
                Linha(
                    (natureza.capitalize(), i.data, i.descricao, str(i.categoria),
                     situacao(i.situacao, "sim" if natureza == "receita" else ""), *valores),
                    alerta="Custou mais que o previsto" if passou else "",
                    alvo=(f"{natureza}s:detalhe", i.pk),
                )
            )  # fmt: skip
        nome = "Total de receitas" if natureza == "receita" else "Total de despesas"
        totais.append(Linha((nome, "", "", "", "", *soma)))
    colunas = [
        Coluna("Tipo"), Coluna("Data prevista", Tipo.DATA), Coluna("Descrição"),
        Coluna("Categoria"), Coluna("Situação"), Coluna("Previsto", Tipo.DINHEIRO),
        Coluna("Realizado", Tipo.DINHEIRO), Coluna("Falta", Tipo.DINHEIRO),
        Coluna("Diferença", Tipo.DINHEIRO),
    ]  # fmt: skip
    notas = [
        "A diferença só aparece quando a conta foi encerrada por outro valor: negativa quando "
        "saiu ou entrou menos, positiva quando foi mais.",
        "Lançamentos cancelados aparecem na lista e não entram nos totais. Compras no cartão "
        "ficam nos relatórios de faturas e de despesas.",
        "Na conta dividida, os valores são os da conta inteira.",
    ]
    return Tabela(colunas, linhas, totais, notas)


def _valores(item, natureza: str) -> list[int]:
    if item.cancelada_em is not None:
        return [item.previsto, item.realizado, 0, 0]
    if natureza == "despesa":
        diferenca = -item.diferenca
    else:
        encerrada = item.encerrada or item.realizado > item.previsto
        diferenca = item.realizado - item.previsto if encerrada else 0
    return [item.previsto, item.realizado, item.restante, diferenca]
