from datetime import date
from uuid import UUID

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.auditoria.servicos import registrar
from apps.caixa import servicos as caixa
from apps.caixa.servicos import OperacaoInvalida
from apps.cartoes.consultas import competencia_atual
from apps.cartoes.models import Ajuste, Cartao, Compra, PagamentoFatura, Parcela
from apps.cartoes.servicos.faturas import (
    exigir_nao_quitada,
    fatura_na_data,
    obter_fatura,
    travar_cartao,
)
from apps.dominio.datas import somar_meses
from apps.dominio.faturas import dividir
from apps.familia.limites import exigir_divisao_ate, exigir_sem_reembolso
from apps.nucleo.historico import mudancas, retrato
from apps.nucleo.tempo import hoje

TEXTOS = (
    "descricao", "estabelecimento", "categoria", "responsabilidade", "observacoes",
    "custo_informado", "valor_financiado", "condicoes", "cotacao_valor", "cotacao_data",
)  # fmt: skip
ESTRUTURA = ("cartao", "data", "valor_total", "parcelas_total", "pagas_antes", "existente")
CAMPOS = TEXTOS + ESTRUTURA


def _parcelar(compra: Compra, primeira: date | None, valor_parcela: int | None) -> None:
    """Sem `primeira`, a fatura vem da data da compra."""
    if primeira is None:
        if compra.data is None:
            raise OperacaoInvalida("Informe a data da compra ou a primeira fatura.")
        fatura = fatura_na_data(compra.cartao, compra.data)
        if fatura.vencimento < hoje():
            raise OperacaoInvalida(
                f"Pela data, a compra cai na fatura que venceu em {fatura.vencimento:%d/%m/%Y}. "
                "Escolha a primeira fatura ou use Parcelamentos existentes."
            )
        primeira = fatura.competencia
    if valor_parcela is None:
        valores = dividir(compra.valor_total, compra.parcelas_total)[compra.pagas_antes :]
    else:
        valores = [valor_parcela] * (compra.parcelas_total - compra.pagas_antes)
    if min(valores) <= 0:
        raise OperacaoInvalida("O valor é pequeno demais para esse número de parcelas.")
    parcelas = []
    for n, valor in enumerate(valores):
        fatura = obter_fatura(compra.cartao, somar_meses(primeira, n))
        exigir_nao_quitada(fatura)
        parcelas.append(
            Parcela(
                usuario=compra.usuario,
                compra=compra,
                fatura=fatura,
                numero=compra.pagas_antes + n + 1,
                valor=valor,
            )
        )
    Parcela.objects.bulk_create(parcelas)


@transaction.atomic
def criar(
    usuario, dados: dict, *, chave: UUID, primeira: date | None, valor_parcela: int | None, ip: str
) -> Compra:
    caixa.usar_chave(usuario, chave)
    cartao = travar_cartao(usuario, dados["cartao"].pk)
    compra = Compra(usuario=usuario, **{c: dados[c] for c in CAMPOS} | {"cartao": cartao})
    compra.save()
    _parcelar(compra, primeira, valor_parcela)
    registrar(
        "compra.criada", usuario=usuario, objeto=compra, depois=retrato(compra, CAMPOS), ip=ip
    )
    return compra


def criar_da_recorrencia(recorrencia, data: date) -> None:
    """Assinatura no cartão. Se a fatura da data já foi paga, entra na atual."""
    cartao = travar_cartao(recorrencia.usuario, recorrencia.cartao_id)
    fatura = fatura_na_data(cartao, data)
    try:
        exigir_nao_quitada(fatura)
    except OperacaoInvalida:
        fatura = fatura_na_data(cartao, hoje())
    compra = Compra.objects.create(
        usuario=recorrencia.usuario,
        cartao=cartao,
        descricao=recorrencia.descricao,
        categoria_id=recorrencia.categoria_id,
        responsabilidade=recorrencia.responsabilidade,
        data=data,
        valor_total=recorrencia.valor,
        recorrencia=recorrencia,
        ocorrencia=data,
    )
    _parcelar(compra, fatura.competencia, None)


def _travar(usuario, pk: int) -> Compra:
    cartao_id = Compra.objects.do_usuario(usuario).values_list("cartao", flat=True).get(pk=pk)
    travar_cartao(usuario, cartao_id)
    compra = Compra.objects.select_related("cartao", "usuario").get(pk=pk)
    if compra.cancelada_em:
        raise OperacaoInvalida("Esta compra está cancelada.")
    if compra.cartao_id != cartao_id:
        raise OperacaoInvalida("A compra mudou de cartão agora há pouco. Tente de novo.")
    return compra


def na_fatura_automatica(compra: Compra) -> bool:
    """A primeira parcela está na fatura que a data da compra indica?"""
    primeira = compra.parcelas.select_related("fatura").first()
    if primeira is None or compra.data is None:
        return False
    fechamentos = dict(compra.cartao.faturas.values_list("competencia", "fechamento"))
    automatica = competencia_atual(compra.cartao, fechamentos, compra.data)
    return primeira.fatura.competencia == automatica


def tem_historico(compra: Compra) -> bool:
    """Com pagamento, crédito ou antecipação, valores e datas não mudam mais."""
    pagas = PagamentoFatura.objects.filter(estornado=False, fatura__parcelas__compra=compra)
    return (
        compra.antecipacoes.filter(desfeita_em=None).exists()
        or compra.creditos.filter(removido_em=None).exists()
        or pagas.exists()
    )


@transaction.atomic
def editar(
    usuario, pk: int, dados: dict, *, primeira: date | None, valor_parcela: int | None, ip: str
) -> Compra:
    """Sem histórico, tudo pode mudar. Com histórico, só os textos."""
    destino = dados.get("cartao")
    if destino:  # trava os dois cartões sempre na mesma ordem
        list(
            Cartao.objects.select_for_update()
            .filter(usuario=usuario, pk__in=[destino.pk, _cartao_de(usuario, pk)])
            .order_by("pk")
        )
    compra = _travar(usuario, pk)
    refazer = "valor_total" in dados
    if refazer and tem_historico(compra):
        raise OperacaoInvalida("Esta compra já tem pagamento, crédito ou antecipação.")
    if refazer:
        exigir_divisao_ate(compra, dados["valor_total"])
    antes = retrato(compra, CAMPOS)
    for campo in CAMPOS if refazer else TEXTOS:
        if campo in dados:
            setattr(compra, campo, dados[campo])
    compra.save()
    if refazer:
        compra.parcelas.all().delete()
        _parcelar(compra, primeira, valor_parcela)
    if diferencas := mudancas(antes, retrato(compra, CAMPOS)):
        registrar("compra.alterada", usuario=usuario, objeto=compra, ip=ip, **diferencas)
    return compra


def _cartao_de(usuario, pk: int) -> int:
    return Compra.objects.do_usuario(usuario).values_list("cartao", flat=True).get(pk=pk)


@transaction.atomic
def cancelar(usuario, pk: int, ip: str) -> None:
    compra = _travar(usuario, pk)
    if tem_historico(compra):
        raise OperacaoInvalida("Parte desta compra já foi paga. Registre um estorno.")
    exigir_sem_reembolso(compra)
    compra.cancelada_em = timezone.now()
    compra.save(update_fields=["cancelada_em"])
    registrar("compra.cancelada", usuario=usuario, objeto=compra, ip=ip)


def estornavel(compra: Compra) -> int:
    creditos = compra.creditos.filter(removido_em=None).aggregate(s=Sum("valor"))["s"] or 0
    return compra.valor_total + creditos


@transaction.atomic
def estornar(usuario, pk: int, *, chave: UUID, valor: int, ip: str) -> Ajuste:
    """Vira crédito na fatura atual. O que passar dela abate as seguintes."""
    caixa.usar_chave(usuario, chave)
    compra = _travar(usuario, pk)
    if valor > estornavel(compra):
        raise OperacaoInvalida("O estorno passa do valor desta compra.")
    ajuste = Ajuste.objects.create(
        usuario=usuario,
        fatura=fatura_na_data(compra.cartao, hoje()),
        tipo=Ajuste.Tipo.CREDITO,
        valor=-valor,
        descricao=f"Estorno: {compra.descricao}"[:120],
        compra=compra,
        data=hoje(),
    )
    registrar("compra.estornada", usuario=usuario, objeto=compra, depois={"valor": valor}, ip=ip)
    return ajuste
