"""Apoio às telas: endereço, confirmação e filtros de listagem."""

import re
from collections.abc import Callable
from datetime import date

from django.contrib import messages
from django.shortcuts import redirect, render

from apps.caixa.servicos import OperacaoInvalida, configuracao
from apps.dominio.calculos import Situacao
from apps.dominio.datas import limites_do_mes, somar_meses
from apps.nucleo.tempo import hoje

MAXIMO_NA_BUSCA = 200


def ip_de(request) -> str:
    return request.META.get("REMOTE_ADDR", "")


def avisar_se_anterior(request, data: date) -> None:
    """Lançamento anterior ao saldo inicial já está contado nele e não muda o saldo."""
    config = configuracao(request.user)
    if config and data < config.data_inicial:
        messages.warning(
            request,
            f"Este lançamento é anterior a {config.data_inicial:%d/%m/%Y}, data do seu saldo "
            "inicial, e por isso não altera o saldo.",
        )


def confirmar(
    request, *, titulo: str, texto: str, botao: str, voltar: str, destino: str,
    executar: Callable[[], object], sucesso: str,
):  # fmt: skip
    """GET explica a consequência; POST executa."""
    if request.method == "POST":
        try:
            executar()
        except OperacaoInvalida as erro:
            messages.error(request, str(erro))
            return redirect(voltar)
        messages.success(request, sucesso)
        return redirect(destino)
    contexto = {"titulo": titulo, "texto": texto, "botao": botao, "voltar": voltar}
    return render(request, "nucleo/confirmar.html", contexto)


def ler_mes(texto: str) -> date:
    achado = re.fullmatch(r"(20\d\d)-(0[1-9]|1[0-2])", texto)
    return date(int(achado[1]), int(achado[2]), 1) if achado else hoje().replace(day=1)


def filtrar(request, consulta, campo_data: str, situacoes: tuple[Situacao, ...]) -> dict:
    """Mês, texto, categoria e situação. A busca por texto procura em todos os meses."""
    texto = request.GET.get("q", "").strip().replace("\x00", "")[:80]
    categoria = request.GET.get("categoria", "")
    situacao = request.GET.get("situacao", "")
    mes = ler_mes(request.GET.get("mes", ""))
    if texto:
        consulta = consulta.filter(descricao__icontains=texto).order_by(f"-{campo_data}", "-id")
    else:
        inicio, fim = limites_do_mes(mes)
        consulta = consulta.filter(**{f"{campo_data}__range": (inicio, fim)})
    if categoria.isdecimal() and len(categoria) < 15:
        consulta = consulta.filter(categoria_id=categoria)
    itens = list(consulta[: MAXIMO_NA_BUSCA + 1])
    cortado = len(itens) > MAXIMO_NA_BUSCA
    itens = [i for i in itens[:MAXIMO_NA_BUSCA] if situacao in ("", i.situacao)]
    validos = [i for i in itens if i.situacao != Situacao.CANCELADA]
    return {
        "itens": itens,
        "cortado": cortado,
        "mes": mes,
        "anterior": somar_meses(mes, -1),
        "seguinte": somar_meses(mes, 1),
        "q": texto,
        "situacao": situacao,
        "categoria": categoria,
        "situacoes": situacoes,
        "previsto": sum(i.previsto for i in validos),
        "realizado": sum(i.realizado for i in validos),
        "restante": sum(i.restante for i in validos),
    }
