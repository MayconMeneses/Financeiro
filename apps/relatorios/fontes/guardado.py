"""Objetivos e investimentos, na situação de hoje."""

from apps.investimentos.models import Investimento
from apps.relatorios.base import Coluna, Linha, Tabela, Tipo
from apps.reservas.consultas import guardados


def objetivos(usuario, filtros: dict) -> Tabela:
    itens = guardados(usuario)
    linhas = [
        Linha(
            (g.cofre.nome, g.cofre.get_tipo_display(), g.meta, g.total,
             g.restante if g.meta else None, g.percentual if g.meta else None, g.cofre.prazo,
             g.previsao),
            alerta="Prazo vencido" if g.vencido else "",
            alvo=("reservas:detalhe", g.cofre.pk),
        )
        for g in itens
    ]  # fmt: skip
    total = Linha(("Total", "", "", sum(g.total for g in itens), "", "", "", ""))
    colunas = [
        Coluna("Nome"), Coluna("Tipo"), Coluna("Meta", Tipo.DINHEIRO),
        Coluna("Guardado", Tipo.DINHEIRO), Coluna("Falta", Tipo.DINHEIRO),
        Coluna("Concluído", Tipo.PERCENTUAL), Coluna("Prazo", Tipo.DATA),
        Coluna("Previsão no ritmo atual", Tipo.DATA),
    ]  # fmt: skip
    notas = ["A previsão usa a média do que você guardou nos últimos três meses."]
    return Tabela(colunas, linhas, [total], notas)


def investimentos(usuario, filtros: dict) -> Tabela:
    lista = Investimento.objects.do_usuario(usuario).filter(encerrado_em=None)
    lista = list(lista.select_related("cofre").prefetch_related("eventos"))
    linhas = [
        Linha(
            (i.nome, i.instituicao, i.get_tipo_display(), i.cofre.nome if i.cofre else "",
             i.aplicado, i.saldo - i.aplicado, i.saldo),
            alvo=("investimentos:detalhe", i.pk),
        )
        for i in lista
    ]  # fmt: skip
    total = Linha(
        ("Total", "", "", "", sum(i.aplicado for i in lista),
         sum(i.saldo - i.aplicado for i in lista), sum(i.saldo for i in lista))
    )  # fmt: skip
    colunas = [
        Coluna("Nome"), Coluna("Instituição"), Coluna("Tipo"), Coluna("Finalidade"),
        Coluna("Aplicado", Tipo.DINHEIRO), Coluna("Rendimento informado", Tipo.DINHEIRO),
        Coluna("Saldo", Tipo.DINHEIRO),
    ]  # fmt: skip
    notas = ["Todos os valores são os que você informou. Nada é consultado em bancos."]
    return Tabela(colunas, linhas, [total], notas)
