from datetime import timedelta
from uuid import UUID

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.auditoria.servicos import registrar
from apps.caixa.servicos import OperacaoInvalida, usar_chave
from apps.cartoes.servicos.compras import criar_da_recorrencia
from apps.despesas.models import Despesa
from apps.dominio.datas import ocorrencias
from apps.nucleo.historico import retrato
from apps.nucleo.tempo import hoje
from apps.recorrencias.models import Recorrencia

ANTECEDENCIA = timedelta(days=60)
CAMPOS = (
    "descricao", "categoria", "tipo", "valor", "valor_estimado", "forma", "cartao",
    "responsabilidade", "frequencia", "intervalo_dias", "primeira", "termina_em",
)  # fmt: skip


@transaction.atomic
def criar(usuario, dados: dict, *, chave: UUID, ip: str) -> Recorrencia:
    usar_chave(usuario, chave)
    recorrencia = Recorrencia.objects.create(usuario=usuario, **{c: dados[c] for c in CAMPOS})
    registrar(
        "recorrencia.criada",
        usuario=usuario,
        objeto=recorrencia,
        depois=retrato(recorrencia, CAMPOS),
        ip=ip,
    )
    gerar_pendentes(usuario)
    return recorrencia


@transaction.atomic
def gerar_pendentes(usuario) -> int:
    """Cria as contas dos próximos 60 dias. Uma conta excluída pelo usuário não volta.

    No cartão, a compra só existe quando a data chega: antes disso não há obrigação.
    """
    dia = hoje()
    ativas = Recorrencia.objects.do_usuario(usuario).filter(encerrada_em=None)
    em_dia = Q(cartao=None, gerado_ate__gte=dia + ANTECEDENCIA) | Q(
        cartao__isnull=False, gerado_ate__gte=dia
    )
    novas, compras = [], 0
    for r in ativas.exclude(em_dia).order_by("pk").select_for_update(of=("self",)):
        limite = dia if r.cartao_id else dia + ANTECEDENCIA
        ate = min(limite, r.termina_em) if r.termina_em else limite
        datas = ocorrencias(
            r.primeira, r.frequencia, ate, depois_de=r.gerado_ate, dias=r.intervalo_dias or 0
        )
        if r.cartao_id:
            for data in datas:
                criar_da_recorrencia(r, data)
                compras += 1
            datas = iter(())
        novas += [
            Despesa(
                usuario=usuario,
                descricao=r.descricao,
                categoria_id=r.categoria_id,
                tipo=r.tipo,
                previsto=r.valor,
                vencimento=data,
                forma=r.forma,
                responsabilidade=r.responsabilidade,
                recorrencia=r,
                ocorrencia=data,
            )
            for data in datas
        ]
        r.gerado_ate = limite
        r.save(update_fields=["gerado_ate"])
    Despesa.objects.bulk_create(novas)
    return len(novas) + compras


def _futuras_sem_historico(recorrencia: Recorrencia):
    return recorrencia.despesas.filter(
        vencimento__gte=hoje(), pagamentos=None, comprovante=None, cancelada_em=None
    )


def _travar(usuario, pk: int) -> Recorrencia:
    recorrencia = Recorrencia.objects.select_for_update().get(usuario=usuario, pk=pk)
    if recorrencia.encerrada_em:
        raise OperacaoInvalida("Esta recorrência já foi encerrada.")
    return recorrencia


@transaction.atomic
def alterar_valor(usuario, pk: int, valor: int, ip: str) -> int:
    """Vale para as contas de hoje em diante que ainda não têm pagamento."""
    recorrencia = _travar(usuario, pk)
    anterior, recorrencia.valor = recorrencia.valor, valor
    recorrencia.save(update_fields=["valor"])
    ids = list(_futuras_sem_historico(recorrencia).values_list("pk", flat=True))
    Despesa.objects.filter(pk__in=ids).update(previsto=valor)
    registrar(
        "recorrencia.valor_alterado",
        usuario=usuario,
        objeto=recorrencia,
        antes={"valor": anterior},
        depois={"valor": valor, "contas_atualizadas": len(ids)},
        ip=ip,
    )
    return len(ids)


@transaction.atomic
def encerrar(usuario, pk: int, ip: str) -> int:
    recorrencia = _travar(usuario, pk)
    recorrencia.encerrada_em = timezone.now()
    recorrencia.save(update_fields=["encerrada_em"])
    ids = list(_futuras_sem_historico(recorrencia).values_list("pk", flat=True))
    Despesa.objects.filter(pk__in=ids).delete()
    registrar(
        "recorrencia.encerrada",
        usuario=usuario,
        objeto=recorrencia,
        depois={"contas_removidas": len(ids)},
        ip=ip,
    )
    return len(ids)
