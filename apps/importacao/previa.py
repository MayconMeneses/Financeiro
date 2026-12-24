"""Monta e grava uma página da prévia."""

from django.db import transaction
from django.db.models import Count, Q, Sum

from apps.categorias.models import Categoria
from apps.dominio.dinheiro import escrever_reais
from apps.importacao.alvos import Abertos, Alvo, abertos
from apps.importacao.destinos import motivo_da_recusa
from apps.importacao.forms import LinhaForm
from apps.importacao.models import LinhaImportacao, LoteImportacao
from apps.importacao.servicos import do_corpo, travar

Destino = LinhaImportacao.Destino
POR_PAGINA = 15
VISTAS = {
    "": ("Todas", Q()),
    "importar": ("Para importar", ~Q(destino=Destino.IGNORAR)),
    "fora": ("Fora", Q(destino=Destino.IGNORAR)),
    "erros": ("Com erro", ~Q(erro="") & ~Q(destino=Destino.IGNORAR)),
}


def _grupo(texto: str, destino: str, alvos: list[Alvo]) -> list:
    itens = [
        (f"{destino}:{a.pk}", f"{a.nome}, {a.data:%d/%m/%Y}, falta {escrever_reais(a.restante)}")
        for a in alvos
    ]
    return [(texto, itens)] if itens else []


def escolhas(linha: LinhaImportacao, cartao: bool, contas: Abertos) -> list:
    """Só destinos que combinam com o sinal do valor."""
    basicas = [("ignorar", "Não importar")]
    if cartao:
        return [*basicas, ("compra", "Compra no cartão")]
    saidas = [
        ("despesa", "Nova despesa paga"),
        *_grupo("Pagar conta já cadastrada", "baixar", contas.despesas),
        *_grupo("Quitar conta por este valor", "quitar", contas.despesas),
        *_grupo("Pagar fatura", "fatura", contas.faturas),
    ]
    entradas = [
        ("receita", "Nova receita recebida"),
        *_grupo("Receber receita já prevista", "receber", contas.receitas),
        *_grupo("Encerrar receita por este valor", "encerrar", contas.receitas),
    ]
    if not linha.valor:
        return [*basicas, *saidas, *entradas]
    return [*basicas, *(saidas if linha.valor < 0 else entradas)]


def _inicial(linha: LinhaImportacao) -> dict:
    escolha = f"{linha.destino}:{linha.alvo}" if linha.alvo else linha.destino
    return {
        "escolha": escolha, "categoria": linha.categoria_id, "descricao": linha.descricao,
        "data": linha.data, "valor": linha.valor, "forma": linha.forma,
    }  # fmt: skip


def formularios(lote: LoteImportacao, linhas: list[LinhaImportacao], dados=None) -> list:
    contas = abertos(lote.usuario)
    categorias = (
        Categoria.objects.do_usuario(lote.usuario)
        .filter(arquivada=False)
        .select_related("pai")
        .order_by("natureza", "nome")
    )
    if lote.cartao_id:
        categorias = categorias.filter(natureza="despesa")
    return [
        (
            linha,
            LinhaForm(
                dados, prefix=f"l{linha.numero}", initial=_inicial(linha), categorias=categorias,
                escolhas=escolhas(linha, bool(lote.cartao_id), contas),
            ),
        )
        for linha in linhas
    ]  # fmt: skip


@transaction.atomic
def salvar(usuario, pk: int, numeros: list[int], dados) -> tuple[LoteImportacao, list]:
    """Grava as linhas válidas da página. As outras voltam com a mensagem ao lado."""
    lote = travar(usuario, pk)
    linhas = list(do_corpo(lote).filter(numero__in=numeros))
    pares = formularios(lote, linhas, dados)
    for linha, form in pares:
        if not form.is_valid():
            # Uma linha que não será importada pode continuar sem data ou valor.
            if form.data.get(form.add_prefix("escolha")) == "ignorar":
                linha.destino, linha.alvo = Destino.IGNORAR, None
                linha.save(update_fields=["destino", "alvo"])
                form.errors.clear()
            continue
        limpos = form.cleaned_data
        linha.destino, _, alvo = limpos["escolha"].partition(":")
        linha.alvo = int(alvo) if alvo else None
        for campo in ("categoria", "descricao", "data", "valor", "forma"):
            setattr(linha, campo, limpos[campo])
        linha.erro = motivo_da_recusa(lote, linha)
        linha.save(
            update_fields=[
                "destino", "alvo", "categoria", "descricao", "data", "valor", "forma", "erro",
            ]
        )  # fmt: skip
    return lote, pares


def resumo(lote: LoteImportacao) -> dict:
    """Quantidade e soma por destino, só do que está escolhido."""
    escolhidas = do_corpo(lote).exclude(destino=Destino.IGNORAR)
    grupos = escolhidas.values("destino").annotate(quantas=Count("pk"), soma=Sum("valor"))
    itens = [
        {"nome": Destino(g["destino"]).label, "quantas": g["quantas"], "soma": g["soma"] or 0}
        for g in grupos.order_by("destino")
    ]
    return {
        "itens": itens,
        "escolhidas": sum(i["quantas"] for i in itens),
        "fora": do_corpo(lote).filter(destino=Destino.IGNORAR).count(),
        "erros": escolhidas.exclude(erro="").count(),
        "repetidas": escolhidas.exclude(repetida="").count(),
        "saldo": sum(i["soma"] for i in itens),
    }
