"""Alertas calculados na hora, a partir dos mesmos números das telas."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta

from django.db import models
from django.urls import reverse

from apps.alertas.models import PreferenciaAlertas
from apps.cartoes.models import Compra
from apps.copias.situacao import aviso as aviso_das_copias
from apps.dominio.datas import dia_sem_expediente
from apps.dominio.dinheiro import escrever_reais
from apps.familia.models import Divisao
from apps.nucleo.tempo import hoje
from apps.reservas.consultas import guardados
from apps.reservas.models import Cofre
from apps.sobras.consultas import sobras

RECENTE = timedelta(days=30)
META_PERTO = 80  # percentual da meta


class Tipo(models.TextChoices):
    COPIA = "copia", "Cópia de segurança pede atenção"
    SALDO = "saldo", "Dinheiro insuficiente"
    CONTA_VENCIDA = "conta_vencida", "Conta vencida"
    FATURA_ATRASADA = "fatura_atrasada", "Fatura em atraso"
    ORCAMENTO_ACIMA = "orcamento_acima", "Orçamento ultrapassado"
    CONTA = "conta", "Conta próxima do vencimento"
    FATURA = "fatura", "Fatura próxima do vencimento"
    ORCAMENTO_PERTO = "orcamento_perto", "Limite de orçamento próximo"
    REEMBOLSO = "reembolso", "Reembolso pendente"
    PARCELAS = "parcelas", "Parcelas de faturas futuras"
    PARCELADA_ALTA = "parcelada_alta", "Compra parcelada de valor elevado"
    ECONOMIA = "economia", "Economia identificada"
    META_PERTO = "meta_perto", "Meta próxima de ser alcançada"
    RESERVA_ABAIXO = "reserva_abaixo", "Reserva abaixo da meta"
    ANTECIPAR = "antecipar", "Possibilidade de antecipar parcelas"


URGENTES = {Tipo.COPIA, Tipo.SALDO, Tipo.CONTA_VENCIDA, Tipo.FATURA_ATRASADA, Tipo.ORCAMENTO_ACIMA}


@dataclass(frozen=True)
class Alerta:
    tipo: Tipo
    texto: str
    url: str

    @property
    def urgente(self) -> bool:
        return self.tipo in URGENTES


def preferencias(usuario) -> PreferenciaAlertas:
    atual = PreferenciaAlertas.objects.do_usuario(usuario).first()
    return atual or PreferenciaAlertas(usuario=usuario)


def _quando(data: date) -> str:
    dias = (data - hoje()).days
    prazo = {0: "vence hoje", 1: "vence amanhã"}.get(dias, f"vence em {dias} dias")
    fechado = dia_sem_expediente(data)
    return f"{prazo}, {data:%d/%m}" + (f" ({fechado}: confira se dá para pagar)" if fechado else "")


def _vencimentos(resumo: dict, antecedencia: int) -> Iterator[Alerta]:
    ate = hoje() + timedelta(days=antecedencia)
    for d in resumo["atrasadas"]:
        texto = f"{d.descricao} venceu em {d.vencimento:%d/%m}: {escrever_reais(d.restante)}."
        yield Alerta(Tipo.CONTA_VENCIDA, texto, reverse("despesas:detalhe", args=[d.pk]))
    for d in resumo["abertas"]:
        if hoje() <= d.vencimento <= ate:
            texto = f"{d.descricao} {_quando(d.vencimento)}: {escrever_reais(d.restante)}."
            yield Alerta(Tipo.CONTA, texto, reverse("despesas:detalhe", args=[d.pk]))
    for e in resumo["todas_faturas"]:
        url, valor = reverse("cartoes:fatura", args=[e.fatura.pk]), escrever_reais(e.restante)
        if e.fatura.vencimento < hoje():
            texto = f"Fatura {e.fatura.cartao} venceu em {e.fatura.vencimento:%d/%m}: {valor}."
            yield Alerta(Tipo.FATURA_ATRASADA, texto, url)
        elif e.fatura.vencimento <= ate:
            texto = f"Fatura {e.fatura.cartao} {_quando(e.fatura.vencimento)}: {valor}."
            yield Alerta(Tipo.FATURA, texto, url)


def _orcamento(resumo: dict, percentual: int) -> Iterator[Alerta]:
    for i in resumo["orcamento"]:
        linha, url = i.linha, reverse("orcamento:quadro")
        if linha.excesso:
            texto = f"{i.categoria}: {escrever_reais(linha.excesso)} acima do orçamento."
            yield Alerta(Tipo.ORCAMENTO_ACIMA, texto, url)
        elif linha.orcado and linha.percentual >= percentual:
            resta = escrever_reais(linha.restante)
            texto = f"{i.categoria}: {linha.percentual}% do orçamento usado. Restam {resta}."
            yield Alerta(Tipo.ORCAMENTO_PERTO, texto, url)


def _cartoes(usuario, resumo: dict, percentual_renda: int) -> Iterator[Alerta]:
    if futuras := resumo["parcelas_futuras"]:
        texto = f"Há {escrever_reais(futuras)} em parcelas de faturas futuras."
        yield Alerta(Tipo.PARCELAS, texto, reverse("cartoes:parcelamentos"))
    minimo = resumo["config"].renda_referencia * percentual_renda // 100
    compras = Compra.objects.do_usuario(usuario).filter(cancelada_em=None, parcelas_total__gt=1)
    if minimo:
        for c in compras.filter(data__gte=hoje() - RECENTE, valor_total__gte=minimo):
            texto = f"{c.descricao}: {escrever_reais(c.valor_total)} em {c.parcelas_total} vezes."
            yield Alerta(Tipo.PARCELADA_ALTA, texto, reverse("cartoes:compra", args=[c.pk]))
    if resumo["para_gastar"] <= 0:
        return
    futuras_abertas = [e.fatura.pk for e in resumo["todas_faturas"] if not e.exigivel]
    antecipaveis = compras.filter(
        parcelas__fatura__in=futuras_abertas, parcelas__antecipacao__isnull=True
    )
    if antecipaveis.exists():
        texto = "Você tem dinheiro livre e parcelas futuras. Consulte no banco se há desconto."
        yield Alerta(Tipo.ANTECIPAR, texto, reverse("cartoes:parcelamentos"))


def _outros(usuario) -> Iterator[Alerta]:
    divisoes = Divisao.objects.do_usuario(usuario).select_related("pessoa", "despesa", "compra")
    for d in divisoes.prefetch_related("reembolsos"):
        if d.pendente:
            texto = f"{d.pessoa} ainda deve {escrever_reais(d.pendente)} de {d.conta.descricao}."
            yield Alerta(Tipo.REEMBOLSO, texto, reverse("familia:divisao", args=[d.pk]))
    for s in sobras(usuario):
        conta = s.despesa.descricao
        if s.excedente:
            texto = f"{conta}: a economia mudou e {escrever_reais(s.excedente)} ficaram a mais."
        elif s.destinacao is None and s.despesa.vencimento >= hoje() - RECENTE:
            texto = f"{conta} custou {escrever_reais(s.economia)} a menos. Escolha o destino."
        else:
            continue
        yield Alerta(Tipo.ECONOMIA, texto, reverse("sobras:lista"))
    for g in guardados(usuario):
        tela = reverse("reservas:detalhe", args=[g.cofre.pk])
        if g.restante and g.percentual >= META_PERTO:
            texto = f"{g.cofre}: {g.percentual}% da meta. Faltam {escrever_reais(g.restante)}."
            yield Alerta(Tipo.META_PERTO, texto, tela)
        elif g.restante and g.cofre.tipo == Cofre.Tipo.RESERVA:
            texto = f"Faltam {escrever_reais(g.restante)} para a meta da reserva de emergência."
            yield Alerta(Tipo.RESERVA_ABAIXO, texto, tela)


def alertas(usuario, resumo: dict) -> list[Alerta]:
    """`resumo` é o de planejamento.servicos.atualizar. Os mais urgentes vêm primeiro."""
    if not resumo:
        return []
    escolhas = preferencias(usuario)
    todos = []
    if texto := aviso_das_copias(usuario):
        todos.append(Alerta(Tipo.COPIA, texto, reverse("copias:lista")))
    if falta := resumo["orientacao"].falta_para_fechar:
        texto = f"Faltam {escrever_reais(falta)} para fechar as contas."
        todos.append(Alerta(Tipo.SALDO, texto, reverse("planejamento:recebimento")))
    todos += _vencimentos(resumo, escolhas.antecedencia)
    todos += _orcamento(resumo, escolhas.percentual_orcamento)
    todos += _cartoes(usuario, resumo, escolhas.percentual_renda)
    todos += _outros(usuario)
    ordem = list(Tipo)
    ligados = [a for a in todos if a.tipo.value not in escolhas.desligados]
    return sorted(ligados, key=lambda a: ordem.index(a.tipo))
