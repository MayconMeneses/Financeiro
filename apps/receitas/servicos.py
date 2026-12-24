from datetime import date
from uuid import UUID

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.auditoria.servicos import registrar
from apps.caixa import servicos as caixa
from apps.caixa.servicos import OperacaoInvalida
from apps.dominio.calculos import renda_de_referencia
from apps.dominio.datas import somar_meses
from apps.nucleo.historico import mudancas, retrato
from apps.nucleo.tempo import hoje
from apps.receitas.models import Recebimento, Receita

CAMPOS = (
    "descricao", "origem", "categoria", "previsto", "data_prevista", "extraordinaria",
    "observacoes",
)  # fmt: skip


def _travar(usuario, pk: int) -> Receita:
    """Trava a receita e só depois soma, para dois registros simultâneos não se perderem."""
    Receita.objects.select_for_update().get(usuario=usuario, pk=pk)
    return Receita.objects.do_usuario(usuario).com_total().get(pk=pk)


@transaction.atomic
def criar(usuario, dados: dict, *, chave: UUID, recebida: dict | None, ip: str) -> Receita:
    caixa.usar_chave(usuario, chave)
    receita = Receita.objects.create(usuario=usuario, **{c: dados[c] for c in CAMPOS})
    registrar(
        "receita.criada", usuario=usuario, objeto=receita, depois=retrato(receita, CAMPOS), ip=ip
    )
    if recebida:
        _receber(_travar(usuario, receita.pk), encerrar=False, ip=ip, **recebida)
    return receita


@transaction.atomic
def editar(usuario, pk: int, dados: dict, ip: str) -> Receita:
    receita = _travar(usuario, pk)
    if receita.cancelada_em:
        raise OperacaoInvalida("Uma receita cancelada não pode ser alterada.")
    antes = retrato(receita, CAMPOS)
    for campo in CAMPOS:
        setattr(receita, campo, dados[campo])
    receita.save(update_fields=CAMPOS)
    if diferencas := mudancas(antes, retrato(receita, CAMPOS)):
        registrar("receita.alterada", usuario=usuario, objeto=receita, ip=ip, **diferencas)
    return receita


def _receber(
    receita: Receita, *, valor: int, data: date, forma: str, encerrar: bool, ip: str
) -> Recebimento:
    if receita.cancelada_em:
        raise OperacaoInvalida("Esta receita está cancelada.")
    if receita.restante == 0:
        raise OperacaoInvalida("Esta receita já foi recebida.")
    if valor < receita.restante and encerrar:
        receita.encerrada = True
        receita.save(update_fields=["encerrada"])
    movimento = caixa.lancar(
        receita.usuario, data=data, valor=valor, forma=forma, descricao=receita.descricao
    )
    recebimento = Recebimento.objects.create(
        usuario=receita.usuario, receita=receita, movimento=movimento, valor=valor, data=data
    )
    registrar(
        "receita.recebida",
        usuario=receita.usuario,
        objeto=receita,
        depois={"valor": valor, "data": data.isoformat(), "forma": forma, "encerrada": encerrar},
        ip=ip,
    )
    return recebimento


@transaction.atomic
def receber(usuario, pk: int, *, chave: UUID, **dados) -> Recebimento:
    caixa.usar_chave(usuario, chave)
    return _receber(_travar(usuario, pk), **dados)


def _estornar(recebimento: Recebimento, ip: str) -> None:
    caixa.estornar(recebimento.movimento)
    recebimento.estornado = True
    recebimento.save(update_fields=["estornado"])
    registrar(
        "receita.recebimento_estornado",
        usuario=recebimento.usuario,
        objeto=recebimento.receita,
        antes={"valor": recebimento.valor, "data": recebimento.data.isoformat()},
        ip=ip,
    )


@transaction.atomic
def estornar_recebimento(usuario, pk: int, ip: str) -> Receita:
    receita_id = (
        Recebimento.objects.do_usuario(usuario).values_list("receita", flat=True).get(pk=pk)
    )
    receita = _travar(usuario, receita_id)
    recebimento = Recebimento.objects.select_related("movimento").get(pk=pk)
    if recebimento.estornado:
        raise OperacaoInvalida("Este recebimento já foi estornado.")
    _estornar(recebimento, ip)
    if receita.encerrada:
        receita.encerrada = False
        receita.save(update_fields=["encerrada"])
    return receita


@transaction.atomic
def cancelar(usuario, pk: int, ip: str) -> None:
    receita = _travar(usuario, pk)
    if receita.cancelada_em:
        raise OperacaoInvalida("Esta receita já está cancelada.")
    for recebimento in receita.recebimentos.filter(estornado=False).select_related("movimento"):
        _estornar(recebimento, ip)
    receita.cancelada_em = timezone.now()
    receita.save(update_fields=["cancelada_em"])
    registrar("receita.cancelada", usuario=usuario, objeto=receita, ip=ip)


@transaction.atomic
def excluir(usuario, pk: int, ip: str) -> None:
    receita = _travar(usuario, pk)
    if receita.recebimentos.exists() or receita.comprovante_set.exists():
        raise OperacaoInvalida("Esta receita tem histórico. Cancele em vez de excluir.")
    registrar(
        "receita.excluida", usuario=usuario, objeto=receita, antes=retrato(receita, CAMPOS), ip=ip
    )
    receita.delete()


def totais_dos_ultimos_meses(usuario) -> list[int]:
    """Recebido por mês completo, sem as extraordinárias, a partir do primeiro recebimento."""
    validos = Recebimento.objects.do_usuario(usuario).filter(
        estornado=False, receita__extraordinaria=False
    )
    primeiro = validos.order_by("data").values_list("data", flat=True).first()
    if primeiro is None:
        return []
    inicio_deste_mes = hoje().replace(day=1)
    meses, cursor = [], max(primeiro.replace(day=1), somar_meses(inicio_deste_mes, -6))
    while cursor < inicio_deste_mes:
        proximo = somar_meses(cursor, 1)
        soma = validos.filter(data__gte=cursor, data__lt=proximo).aggregate(t=Sum("valor"))["t"]
        meses.append(soma or 0)
        cursor = proximo
    return meses


def renda_sugerida(usuario) -> int | None:
    return renda_de_referencia(totais_dos_ultimos_meses(usuario))
