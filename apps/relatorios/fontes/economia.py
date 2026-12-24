"""Economia identificada e reembolsos que ainda não chegaram."""

from apps.cartoes.models import Antecipacao
from apps.dominio.datas import limites_do_mes
from apps.familia.consultas import divisoes_de
from apps.relatorios.base import Coluna, Linha, Tabela, Tipo, confere, da_categoria
from apps.sobras.consultas import sobras


def economia(usuario, filtros: dict) -> Tabela:
    de, ate = filtros["de"], limites_do_mes(filtros["ate"])[1]

    def serve(conta) -> bool:
        return da_categoria(filtros, conta.categoria) and confere(
            filtros, responsabilidade=conta.responsabilidade
        )

    contas = [
        (s.despesa.vencimento, s.despesa.descricao, "Conta quitada por menos", s.despesa.previsto,
         s.despesa.realizado, s.economia, ("despesas:detalhe", s.despesa.pk), s.despesa.categoria)
        for s in sobras(usuario)
        if s.economia and de <= s.despesa.vencimento <= ate and serve(s.despesa)
    ]  # fmt: skip
    antecipacoes = Antecipacao.objects.do_usuario(usuario).filter(
        desfeita_em=None, compra__cancelada_em=None, data__range=(de, ate)
    )
    adiantadas = [
        (a.data, a.compra.descricao, "Parcelas antecipadas", a.nominal, a.valor, a.economia,
         ("cartoes:compra", a.compra_id), a.compra.categoria)
        for a in antecipacoes.select_related("compra__categoria__pai")
        if a.economia > 0 and serve(a.compra)
    ]  # fmt: skip
    linhas = [
        Linha((data, nome, str(categoria), origem, antes, depois, valor), alvo=alvo)
        for data, nome, origem, antes, depois, valor, alvo, categoria in sorted(
            contas + adiantadas, key=lambda i: (i[0], i[1])
        )
    ]
    vazias = ("", "", "", "", "")
    totais = [
        Linha(("Em contas quitadas", *vazias, sum(c[5] for c in contas))),
        Linha(("Em antecipações", *vazias, sum(a[5] for a in adiantadas))),
        Linha(("Total", *vazias, sum(i[5] for i in contas + adiantadas))),
    ]
    colunas = [
        Coluna("Data", Tipo.DATA), Coluna("Descrição"), Coluna("Categoria"), Coluna("Origem"),
        Coluna("Previsto", Tipo.DINHEIRO), Coluna("Pago", Tipo.DINHEIRO),
        Coluna("Economia", Tipo.DINHEIRO),
    ]  # fmt: skip
    notas = [
        "Só existe economia em conta que você marcou como quitada por menos ou em parcela "
        "antecipada com desconto. Conta paga em parte não é economia.",
    ]
    return Tabela(colunas, linhas, totais, notas)


def reembolsos(usuario, filtros: dict) -> Tabela:
    lista = [
        d for d in divisoes_de(usuario) if d.pendente and da_categoria(filtros, d.conta.categoria)
    ]
    lista.sort(key=lambda d: (d.pessoa.nome.casefold(), d.criada_em))
    linhas = [
        Linha(
            (d.pessoa.nome, d.conta.descricao, str(d.conta.categoria), d.valor, d.recebido,
             d.pendente),
            alvo=("familia:divisao", d.pk),
        )
        for d in lista
    ]  # fmt: skip
    total = Linha(
        ("Total", "", "", sum(d.valor for d in lista), sum(d.recebido for d in lista),
         sum(d.pendente for d in lista))
    )  # fmt: skip
    colunas = [
        Coluna("Pessoa"), Coluna("Conta"), Coluna("Categoria"),
        Coluna("Parte dela", Tipo.DINHEIRO), Coluna("Já devolveu", Tipo.DINHEIRO),
        Coluna("Falta devolver", Tipo.DINHEIRO),
    ]  # fmt: skip
    notas = ["Mostra a situação de hoje. O valor só entra no saldo quando a pessoa pagar."]
    return Tabela(colunas, linhas, [total], notas)
