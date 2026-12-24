from datetime import date

from django.db import transaction

from apps.auditoria.servicos import registrar
from apps.caixa.models import Configuracao
from apps.caixa.servicos import OperacaoInvalida
from apps.categorias.models import Categoria
from apps.dominio.orcamento import remanejar
from apps.nucleo.tempo import hoje
from apps.orcamento.consultas import Item, quadro, vigentes
from apps.orcamento.models import OrcamentoVersao


def _travar(usuario) -> None:
    Configuracao.objects.select_for_update().get(usuario=usuario)


@transaction.atomic
def definir(
    usuario, categoria: Categoria, *, mes: date, valor: int | None, so_este_mes: bool, ip: str
) -> None:
    """Valor vazio retira o orçamento da categoria. Meses passados não mudam."""
    _travar(usuario)
    if mes < hoje().replace(day=1):
        raise OperacaoInvalida("O orçamento de um mês passado não pode ser alterado.")
    anterior = vigentes(usuario, mes).get(categoria.pk)
    OrcamentoVersao.objects.create(
        usuario=usuario, categoria=categoria, mes=mes, valor=valor, so_este_mes=so_este_mes
    )
    depois = {"valor": valor, "mes": mes.isoformat(), "so_este_mes": so_este_mes}
    registrar(
        "orcamento.definido", usuario=usuario, objeto=categoria, antes={"valor": anterior},
        depois=depois, ip=ip,
    )  # fmt: skip


def sugerir(itens: list[Item], categoria_pk: int) -> list[tuple[Item, int]]:
    """Cortes em categorias não essenciais com folga, para cobrir o excesso de uma categoria."""
    por_pk = {i.categoria.pk: i for i in itens if i.linha.orcado is not None}
    alvo = por_pk.get(categoria_pk)
    if alvo is None:
        return []
    folgas = [
        (pk, i.linha.restante) for pk, i in por_pk.items() if pk != categoria_pk and not i.essencial
    ]
    return [(por_pk[pk], corte) for pk, corte in remanejar(alvo.linha.excesso, folgas)]


def assinatura(cortes: list[tuple[Item, int]]) -> str:
    return "|".join(f"{i.categoria.pk}:{i.linha.orcado}:{corte}" for i, corte in cortes)


@transaction.atomic
def aplicar_sugestao(usuario, categoria: Categoria, *, visto: str, ip: str) -> None:
    """Vale só neste mês. Recusa se os números mudaram desde que a pessoa viu a sugestão."""
    _travar(usuario)
    mes = hoje().replace(day=1)
    itens = quadro(usuario, mes)
    cortes = sugerir(itens, categoria.pk)
    if not cortes or assinatura(cortes) != visto:
        raise OperacaoInvalida("Os números mudaram. Confira a nova sugestão antes de aplicar.")
    orcado = next(i.linha.orcado for i in itens if i.categoria.pk == categoria.pk) or 0
    novos = {i.categoria: (i.linha.orcado or 0) - corte for i, corte in cortes}
    novos[categoria] = orcado + sum(corte for _, corte in cortes)
    OrcamentoVersao.objects.bulk_create(
        OrcamentoVersao(usuario=usuario, categoria=c, mes=mes, valor=v, so_este_mes=True)
        for c, v in novos.items()
    )
    depois = {str(c.pk): v for c, v in novos.items()}
    registrar("orcamento.remanejado", usuario=usuario, objeto=categoria, depois=depois, ip=ip)
