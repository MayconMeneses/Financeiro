"""Sugere destino, categoria e forma para cada linha. Na dúvida, não importa e explica."""

import re
from collections.abc import Sequence
from datetime import date, timedelta

from apps.caixa.models import FormaPagamento
from apps.cartoes.models import Compra
from apps.despesas.models import Despesa
from apps.importacao.alvos import Abertos, Alvo, abertos
from apps.importacao.faturas import recusas
from apps.importacao.interpretar import simples
from apps.importacao.models import LinhaImportacao, LoteImportacao
from apps.receitas.models import Receita

Destino = LinhaImportacao.Destino
DIAS = 10
FORMAS = (
    (r"pix\b", FormaPagamento.PIX),
    ("boleto", FormaPagamento.BOLETO),
    (r"ted\b", FormaPagamento.TRANSFERENCIA),
    (r"doc\b", FormaPagamento.TRANSFERENCIA),
    ("transf", FormaPagamento.TRANSFERENCIA),
    ("debito", FormaPagamento.DEBITO),
    ("compra", FormaPagamento.DEBITO),
    ("saque", FormaPagamento.DINHEIRO),
)
GUARDADO = re.compile(r"\b(aplicacao|aplic|resgate|rdb|cdb|poupanca|cofrinho|caixinha|invest)")
FATURA = re.compile(r"\b(fatura|pagamento (de |do )?cartao|pgto cartao)")
PARCELA = re.compile(r"\b(?:parcela |parc\.? ?)?(\d{1,2}) ?(?:/|de) ?(\d{1,2})\b")


def _forma(texto: str) -> str:
    return next((f for p, f in FORMAS if re.search(rf"\b{p}", texto)), FormaPagamento.OUTRO)


def categorias_usadas(usuario) -> dict[tuple[str, str], int]:
    """Última categoria de cada descrição, separada por natureza."""
    usadas: dict[tuple[str, str], int] = {}
    fontes = (("despesa", Despesa), ("despesa", Compra), ("receita", Receita))
    for natureza, modelo in fontes:
        minhas = modelo._default_manager.filter(usuario=usuario, categoria__arquivada=False)
        for texto, categoria in minhas.order_by("pk").values_list("descricao", "categoria"):
            usadas[natureza, simples(texto)] = categoria
    return usadas


def eh_parcela(texto: str) -> bool:
    achado = PARCELA.search(simples(texto))
    return achado is not None and int(achado[2]) >= 2 and 1 <= int(achado[1]) <= int(achado[2])


def _servem(linha: LinhaImportacao, alvos: list[Alvo], usados: set) -> list[Alvo]:
    """Mesmo valor e data próxima. Cada lançamento só é sugerido uma vez."""
    folga = timedelta(days=DIAS)
    return [
        a
        for a in alvos
        if a.restante == abs(linha.valor or 0)
        and linha.data
        and abs(a.data - linha.data) <= folga
        and a not in usados
    ]


def _da_conta(linha: LinhaImportacao, contas: Abertos, usados: set) -> None:
    texto = simples(linha.descricao)
    saida = (linha.valor or 0) < 0
    if saida and FATURA.search(texto):
        lista, destino = contas.faturas, Destino.FATURA
        aviso = "Parece pagamento de fatura, que não é uma nova despesa. Escolha a fatura."
    elif GUARDADO.search(texto):
        linha.aviso = "Parece dinheiro guardado ou resgatado. Registre em Dinheiro guardado."
        return
    elif saida:
        lista, destino, aviso = contas.despesas, Destino.BAIXAR, ""
    else:
        lista, destino, aviso = contas.receitas, Destino.RECEBER, ""
    servem = _servem(linha, lista, usados)
    if len(servem) == 1:
        usados.add(servem[0])
        linha.destino, linha.alvo = destino, servem[0].pk
    elif servem:
        linha.aviso = "Mais de um lançamento em aberto tem este valor. Escolha qual é."
    elif aviso:
        linha.aviso = aviso
    else:
        linha.destino = Destino.DESPESA if saida else Destino.RECEITA


def _do_cartao(linha: LinhaImportacao, fechadas: dict[date, str]) -> None:
    if (linha.valor or 0) > 0:
        linha.aviso = "É um crédito na fatura: pagamento ou estorno. Registre na própria fatura."
    elif eh_parcela(linha.descricao):
        linha.aviso = (
            "Parece parcela de uma compra. Cadastre em Parcelamentos existentes, "
            "para as próximas também entrarem."
        )
    elif linha.data in fechadas:
        linha.aviso = fechadas[linha.data]
    else:
        linha.destino = Destino.COMPRA


def sugerir_destinos(
    lote: LoteImportacao, linhas: Sequence[LinhaImportacao], repetidas: dict[int, str]
) -> None:
    contas = abertos(lote.usuario)
    usados: set[Alvo] = set()
    datas = {i.data for i in linhas if i.data}
    fechadas = recusas(lote.usuario, lote.cartao, datas) if lote.cartao else {}
    usadas = categorias_usadas(lote.usuario)
    for linha in linhas:
        linha.destino, linha.alvo = Destino.IGNORAR, None
        linha.repetida = repetidas.get(linha.numero, "")[:200]
        texto = simples(linha.descricao)
        linha.forma = _forma(texto)
        natureza = "receita" if (linha.valor or 0) > 0 else "despesa"
        linha.categoria_id = usadas.get((natureza, texto))
        if linha.repetida or linha.erro:
            continue
        if lote.cartao_id:
            _do_cartao(linha, fechadas)
        else:
            _da_conta(linha, contas, usados)
