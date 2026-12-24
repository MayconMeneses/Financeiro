from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from apps.caixa.servicos import OperacaoInvalida, OperacaoRepetida
from apps.cartoes.consultas import extrato_de, extratos, por_mes
from apps.cartoes.forms import AjusteForm, CartaoForm, PagarFaturaForm
from apps.cartoes.models import Ajuste, Cartao, Fatura, PagamentoFatura
from apps.cartoes.servicos import faturas as servicos
from apps.nucleo.acoes import avisar_se_anterior, confirmar, ip_de
from apps.nucleo.dono import obter_do_usuario
from apps.nucleo.tempo import hoje
from apps.recorrencias.servicos import gerar_pendentes

FORMULARIO = require_http_methods(["GET", "HEAD", "POST"])
REPETIDA = "Este formulário já tinha sido gravado. Nada foi duplicado."


@require_safe
def lista(request):
    gerar_pendentes(request.user)
    servicos.preparar(request.user)
    todos = extratos(request.user)
    cartoes = []
    for cartao in Cartao.objects.do_usuario(request.user):
        meus = [e for e in todos if e.fatura.cartao_id == cartao.pk]
        usado = sum(e.restante for e in meus)
        if cartao.arquivado and not usado:
            continue
        cartoes.append(
            {
                "cartao": cartao,
                "exigiveis": [
                    e for e in meus if e.exigivel and (e.restante or e.situacao == "aberta")
                ],
                "usado": usado,
                "acima": max(0, usado - cartao.limite) if cartao.limite else 0,
                "livre": max(0, cartao.limite - usado) if cartao.limite else None,
            }
        )
    contexto = {
        "cartoes": cartoes,
        "faltam_iniciais": not Cartao.objects.do_usuario(request.user).exists(),
        "total": sum(e.restante for e in todos),
        "meses": por_mes(todos)[:12],
        "arquivados": Cartao.objects.do_usuario(request.user).filter(arquivado=True),
    }
    return render(request, "cartoes/lista.html", contexto)


@require_POST
def iniciais(request):
    servicos.criar_iniciais(request.user, ip_de(request))
    messages.success(request, "Inter e Nubank cadastrados. Confira os dias de cada um.")
    return redirect("cartoes:lista")


def _formulario_do_cartao(request, cartao: Cartao | None):
    inicial = {c: getattr(cartao, c) for c in servicos.CAMPOS} if cartao else {}
    form = CartaoForm(
        request.POST or None, usuario=request.user, initial=inicial, editando=cartao is not None
    )
    if form.is_valid():
        try:
            salvo = servicos.salvar_cartao(
                request.user, cartao.pk if cartao else None, form.cleaned_data, ip_de(request)
            )
        except OperacaoInvalida as erro:
            form.add_error("nome", str(erro))
        else:
            messages.success(request, "Cartão gravado.")
            return redirect("cartoes:cartao", salvo.pk)
    contexto = {
        "form": form,
        "titulo": f"Editar {cartao}" if cartao else "Novo cartão",
        "voltar": reverse("cartoes:cartao", args=[cartao.pk])
        if cartao
        else reverse("cartoes:lista"),
    }
    return render(request, "nucleo/pagina_formulario.html", contexto)


@FORMULARIO
def cartao_novo(request):
    return _formulario_do_cartao(request, None)


@FORMULARIO
def cartao_editar(request, pk: int):
    return _formulario_do_cartao(request, obter_do_usuario(Cartao, request.user, pk=pk))


@require_safe
def cartao(request, pk: int):
    registro = obter_do_usuario(Cartao, request.user, pk=pk)
    contexto = {
        "cartao": registro,
        "extratos": [
            e for e in reversed(extratos(request.user, registro)) if e.total or e.pago or e.exigivel
        ],
        "compras": registro.compras.select_related("categoria__pai")[:10],
    }
    return render(request, "cartoes/cartao.html", contexto)


@require_safe
def fatura(request, pk: int):
    registro = obter_do_usuario(Fatura, request.user, pk=pk)
    parcelas = registro.parcelas.filter(antecipacao=None, compra__cancelada_em=None)
    pagamentos = list(registro.pagamentos.select_related("movimento"))
    contexto = {
        "fatura": registro,
        "e": extrato_de(registro),
        "parcelas": parcelas.select_related("compra__categoria__pai").order_by("compra__data"),
        "ajustes": registro.ajustes.filter(removido_em=None),
        "pagamentos": pagamentos,
        "comprovantes": request.user.comprovante_set.filter(pagamento_fatura__fatura=registro),
    }
    return render(request, "cartoes/fatura.html", contexto)


@FORMULARIO
def pagar(request, pk: int):
    registro = obter_do_usuario(Fatura, request.user, pk=pk)
    e = extrato_de(registro)
    if e.restante == 0:
        messages.info(request, "Esta fatura não tem valor a pagar.")
        return redirect("cartoes:fatura", pk)
    inicial = {"valor": e.restante, "data": hoje(), "forma": "pix"}
    form = PagarFaturaForm(request.POST or None, usuario=request.user, initial=inicial)
    if form.is_valid():
        try:
            servicos.pagar(request.user, pk, ip=ip_de(request), **form.cleaned_data)
        except OperacaoInvalida as erro:
            form.add_error("valor", str(erro))
        except OperacaoRepetida:
            messages.info(request, REPETIDA)
            return redirect("cartoes:fatura", pk)
        else:
            messages.success(request, "Pagamento da fatura registrado.")
            avisar_se_anterior(request, form.cleaned_data["data"])
            return redirect("cartoes:fatura", pk)
    contexto = {
        "form": form,
        "titulo": "Registrar pagamento da fatura",
        "explicacao": "O saldo diminui e a dívida do cartão também. Nenhuma despesa nova é criada.",
        "voltar": reverse("cartoes:fatura", args=[pk]),
        "botao": "Registrar pagamento",
    }
    return render(request, "nucleo/pagina_formulario.html", contexto)


@FORMULARIO
def ajustar(request, pk: int):
    obter_do_usuario(Fatura, request.user, pk=pk)
    form = AjusteForm(request.POST or None, usuario=request.user)
    if form.is_valid():
        try:
            servicos.ajustar(request.user, pk, ip=ip_de(request), **form.cleaned_data)
        except OperacaoInvalida as erro:
            form.add_error("valor", str(erro))
        except OperacaoRepetida:
            messages.info(request, REPETIDA)
            return redirect("cartoes:fatura", pk)
        else:
            messages.success(request, "Lançamento incluído na fatura.")
            return redirect("cartoes:fatura", pk)
    contexto = {
        "form": form,
        "titulo": "Incluir na fatura",
        "explicacao": "Use para o que não é uma compra individual: o valor de uma fatura já em "
        "andamento, juros cobrados pelo banco ou um crédito recebido.",
        "voltar": reverse("cartoes:fatura", args=[pk]),
        "botao": "Incluir",
    }
    return render(request, "nucleo/pagina_formulario.html", contexto)


@FORMULARIO
def estornar(request, pk: int):
    pagamento = obter_do_usuario(PagamentoFatura, request.user, pk=pk)
    voltar = reverse("cartoes:fatura", args=[pagamento.fatura_id])
    return confirmar(
        request, titulo="Estornar este pagamento da fatura?",
        texto="O valor volta ao saldo e à dívida do cartão. O registro continua no histórico.",
        botao="Estornar pagamento", voltar=voltar, destino=voltar, sucesso="Pagamento estornado.",
        executar=lambda: servicos.estornar_pagamento(request.user, pk, ip_de(request)),
    )  # fmt: skip


@FORMULARIO
def remover_ajuste(request, pk: int):
    ajuste = obter_do_usuario(Ajuste, request.user, pk=pk)
    voltar = reverse("cartoes:fatura", args=[ajuste.fatura_id])
    return confirmar(
        request, titulo=f"Remover “{ajuste.descricao}”?",
        texto="O valor deixa de contar nesta fatura. A remoção fica no histórico.",
        botao="Remover lançamento", voltar=voltar, destino=voltar, sucesso="Lançamento removido.",
        executar=lambda: servicos.remover_ajuste(request.user, pk, ip_de(request)),
    )  # fmt: skip
