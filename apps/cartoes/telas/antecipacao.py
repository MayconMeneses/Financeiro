from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from apps.caixa.servicos import OperacaoInvalida, OperacaoRepetida
from apps.cartoes.consultas import extratos
from apps.cartoes.forms import AntecipacaoForm
from apps.cartoes.models import Antecipacao, Compra
from apps.cartoes.servicos import antecipacao as servicos
from apps.dominio.faturas import simular
from apps.nucleo.acoes import confirmar, ip_de
from apps.nucleo.dono import obter_do_usuario
from apps.nucleo.tempo import hoje
from apps.painel.resumo import resumir

FORMULARIO = require_http_methods(["GET", "HEAD", "POST"])


def _simular(usuario, dados: dict, parcelas: list, compra: Compra) -> dict:
    escolhidas = [p for p in parcelas if p.numero in dados["parcelas"]]
    atuais = {e.fatura.pk for e in extratos(usuario, compra.cartao) if e.exigivel}
    resumo = resumir(usuario)
    na_hora = dados["modo"] == "hora"
    resultado = simular(
        nominal=sum(p.valor for p in escolhidas),
        nominal_na_atual=sum(p.valor for p in escolhidas if p.fatura_id in atuais),
        valor=dados["valor"],
        na_hora=na_hora,
        saldo=resumo["livre"].saldo,
        livre=resumo["livre"].total,
        essenciais=resumo["essenciais"],
    )
    return {
        "resultado": resultado,
        "escolhidas": escolhidas,
        "limite": resumo["limite"],
        "reservado": resumo["livre"].reservado,
        "na_hora": na_hora,
        "estimativa": dados["origem"] == "estimativa",
        "dias_da_consulta": (hoje() - dados["consultado_em"]).days,
        "consultado_em": dados["consultado_em"],
    }


@FORMULARIO
def antecipar(request, pk: int):
    """Simula sem gravar. Só registra quando a pessoa declara que já antecipou no banco."""
    compra = obter_do_usuario(Compra, request.user, pk=pk)
    parcelas = [] if compra.cancelada_em else servicos.antecipaveis(compra)
    if not parcelas:
        messages.info(request, "Esta compra não tem parcelas que possam ser antecipadas.")
        return redirect("cartoes:compra", pk)
    inicial = {
        "parcelas": [p.numero for p in parcelas],
        "valor": compra.cotacao_valor,
        "consultado_em": compra.cotacao_data or hoje(),
    }
    form = AntecipacaoForm(
        request.POST or None, usuario=request.user, initial=inicial, parcelas=parcelas
    )
    contexto = {"form": form, "item": compra, "voltar": reverse("cartoes:compra", args=[pk])}
    if form.is_valid():
        dados = form.cleaned_data
        contexto |= _simular(request.user, dados, parcelas, compra)
        # O que será gravado precisa ser o que a pessoa viu na última simulação.
        visto = "|".join(
            str(dados[c]) for c in ("parcelas", "valor", "origem", "consultado_em", "modo", "forma")
        )
        contexto["simulado"] = visto
        if request.POST.get("acao") == "confirmar":
            if request.POST.get("simulado") != visto:
                contexto["erro"] = "Você mudou os dados. Confira o novo resultado e confirme."
            elif contexto["estimativa"]:
                contexto["erro"] = "Para registrar, use o valor informado pelo banco."
            elif request.POST.get("realizada") != "sim":
                contexto["erro"] = "Marque que você já antecipou no aplicativo do banco."
            else:
                return _registrar(request, compra, dados)
    return render(request, "cartoes/antecipar.html", contexto)


def _registrar(request, compra: Compra, dados: dict):
    try:
        servicos.confirmar(
            request.user,
            compra.pk,
            chave=dados["chave"],
            numeros=dados["parcelas"],
            valor=dados["valor"],
            consultado_em=dados["consultado_em"],
            data=hoje(),
            forma=dados["forma"] if dados["modo"] == "hora" else None,
            ip=ip_de(request),
        )
    except OperacaoRepetida:
        messages.info(request, "Esta antecipação já tinha sido registrada. Nada foi duplicado.")
    except OperacaoInvalida as erro:
        messages.error(request, str(erro))
    else:
        messages.success(
            request, "Antecipação registrada. As parcelas saíram das próximas faturas."
        )
    return redirect("cartoes:compra", compra.pk)


@FORMULARIO
def desfazer(request, pk: int):
    registro = obter_do_usuario(Antecipacao, request.user, pk=pk)
    voltar = reverse("cartoes:compra", args=[registro.compra_id])
    return confirmar(
        request, titulo="Desfazer esta antecipação?",
        texto="Use só para corrigir um registro errado. As parcelas voltam às faturas e o valor "
        "pago é anulado. O histórico é mantido.",
        botao="Desfazer antecipação", voltar=voltar, destino=voltar,
        sucesso="Antecipação desfeita.",
        executar=lambda: servicos.desfazer(request.user, pk, ip_de(request)),
    )  # fmt: skip
