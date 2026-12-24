"""Monta os números da tela inicial a partir do domínio. Não define regra nova."""

from apps.caixa import servicos as caixa
from apps.cartoes.consultas import extratos
from apps.cartoes.servicos.faturas import preparar
from apps.despesas.models import Despesa, Pagamento
from apps.dominio import calculos
from apps.dominio.datas import limites_do_mes
from apps.nucleo.tempo import hoje
from apps.orcamento.consultas import essencial, quadro, reserva_do_mes
from apps.receitas.models import Recebimento, Receita
from apps.reservas.consultas import guardado_no_mes, reservado


def resumir(usuario) -> dict:
    config = caixa.configuracao(usuario)
    if config is None:
        return {}
    dia = hoje()
    saldo = calculos.saldo(
        config.saldo_inicial, config.data_inicial, caixa.movimentos_por_dia(usuario)
    )
    abertas = [d for d in _em_aberto(Despesa, usuario) if d.restante]
    a_receber = [r for r in _em_aberto(Receita, usuario) if r.restante]
    limite, por_recebimento = calculos.horizonte(dia, [r.data_prevista for r in a_receber])
    atrasadas = [d for d in abertas if d.vencimento < dia]
    a_vencer = [d for d in abertas if dia <= d.vencimento <= limite]
    preparar(usuario)
    faturas = [e for e in extratos(usuario) if e.restante]
    exigiveis = [e for e in faturas if e.exigivel]
    orcamento = quadro(usuario, dia)
    guardado = guardado_no_mes(usuario, dia)
    livre = calculos.DinheiroLivre(
        saldo=saldo,
        atrasadas=sum(d.restante for d in atrasadas),
        a_vencer=sum(d.restante for d in a_vencer),
        faturas=sum(e.restante for e in exigiveis),
        orcamento_essencial=sum(i.linha.a_reservar for i in orcamento if i.essencial),
        reservado=reservado(usuario),
    )
    inicio, fim = limites_do_mes(dia)
    return {
        "config": config,
        "livre": livre,
        "orientacao": calculos.orientar(livre.total, config.meta_guardar, guardado),
        "guardado_no_mes": guardado,
        "limite": limite,
        "por_recebimento": por_recebimento,
        "atrasadas": atrasadas,
        "faturas": sorted(exigiveis, key=lambda e: e.fatura.vencimento),
        "parcelas_futuras": sum(e.restante for e in faturas if not e.exigivel),
        "essenciais": livre.orcamento_essencial
        + sum(d.restante for d in atrasadas + a_vencer if essencial(d.categoria)),
        "orcamento": orcamento,
        "essencial_seguinte": reserva_do_mes(usuario, limite) if limite > fim else 0,
        "contas": atrasadas + a_vencer,
        "abertas": abertas,
        "todas_faturas": faturas,
        "a_receber": a_receber,
        "proximas": [d for d in abertas if d.vencimento >= dia][:6],
        "pendentes_total": sum(d.restante for d in abertas),
        "recebido_no_mes": _total(Recebimento, usuario, inicio, fim),
        "pago_no_mes": _total(Pagamento, usuario, inicio, fim),
    }


def _em_aberto(modelo, usuario):
    return modelo.objects.do_usuario(usuario).com_total().filter(cancelada_em=None)


def _total(modelo, usuario, inicio, fim) -> int:
    valores = modelo.objects.do_usuario(usuario).filter(
        estornado=False, data__gte=inicio, data__lte=fim
    )
    return sum(valores.values_list("valor", flat=True))
