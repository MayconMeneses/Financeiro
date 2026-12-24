from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_safe

from apps.caixa.servicos import OperacaoInvalida, OperacaoRepetida
from apps.categorias.models import Categoria
from apps.despesas import servicos
from apps.despesas.forms import DespesaForm, PagarForm
from apps.despesas.models import Despesa, Pagamento
from apps.dominio.calculos import Situacao
from apps.familia.consultas import partes_da_conta
from apps.nucleo.acoes import avisar_se_anterior, confirmar, filtrar, ip_de
from apps.nucleo.dono import obter_do_usuario
from apps.nucleo.tempo import hoje
from apps.recorrencias.servicos import gerar_pendentes

FORMULARIO = require_http_methods(["GET", "HEAD", "POST"])
SITUACOES = (
    Situacao.PENDENTE, Situacao.ATRASADA, Situacao.PARCIAL, Situacao.PAGA, Situacao.CANCELADA,
)  # fmt: skip
REPETIDA = "Este formulário já tinha sido gravado. Nada foi duplicado."


def _obter(request, pk: int) -> Despesa:
    obter_do_usuario(Despesa, request.user, pk=pk)
    return Despesa.objects.do_usuario(request.user).com_total().get(pk=pk)


@require_safe
def lista(request):
    gerar_pendentes(request.user)
    minhas = Despesa.objects.do_usuario(request.user).com_total()
    contexto = filtrar(request, minhas, "vencimento", SITUACOES)
    contexto["categorias"] = Categoria.objects.do_usuario(request.user).filter(natureza="despesa")
    return render(request, "despesas/lista.html", contexto)


def _descricoes_usadas(usuario) -> list[str]:
    recentes = (
        Despesa.objects.do_usuario(usuario).order_by("-id").values_list("descricao", flat=True)
    )
    return list(dict.fromkeys(recentes[:200]))[:40]


@require_safe
def sugestao(request):
    """Categoria e forma usadas na última despesa com a mesma descrição."""
    texto = request.GET.get("descricao", "").strip().replace("\x00", "")[:120]
    minhas = Despesa.objects.do_usuario(request.user).filter(categoria__arquivada=False)
    ultima = minhas.filter(descricao__iexact=texto).order_by("-id").first() if texto else None
    if ultima is None:
        return JsonResponse({})
    return JsonResponse({"categoria": ultima.categoria_id, "forma": ultima.forma})


@FORMULARIO
def nova(request):
    inicial = {"vencimento": hoje(), "forma": "pix"}
    origem = request.GET.get("duplicar", "")
    if origem.isdecimal() and len(origem) < 15:
        modelo = _obter(request, int(origem))
        inicial |= {c: getattr(modelo, c) for c in servicos.CAMPOS if c != "vencimento"}
    form = DespesaForm(request.POST or None, usuario=request.user, initial=inicial)
    if form.is_valid():
        dados = form.cleaned_data
        paga = None
        if dados["paga"]:
            paga = {
                "valor": dados["previsto"], "data": dados["vencimento"], "forma": dados["forma"],
            }  # fmt: skip
        try:
            despesa = servicos.criar(
                request.user, dados, chave=dados["chave"], paga=paga, ip=ip_de(request)
            )
        except OperacaoRepetida:
            messages.info(request, REPETIDA)
            return redirect("despesas:lista")
        texto = "Despesa cadastrada e paga." if paga else "Despesa cadastrada."
        messages.success(request, texto)
        if paga:
            avisar_se_anterior(request, dados["vencimento"])
        return redirect("despesas:detalhe", despesa.pk)
    contexto = {
        "form": form, "titulo": "Nova despesa", "descricoes": _descricoes_usadas(request.user),
    }  # fmt: skip
    return render(request, "despesas/formulario.html", contexto)


@require_safe
def detalhe(request, pk: int):
    despesa = _obter(request, pk)
    pagamentos = list(despesa.pagamentos.select_related("movimento"))
    meus = request.user.comprovante_set
    contexto = {
        "item": despesa,
        "pagamentos": pagamentos,
        "comprovantes": meus.filter(despesa=despesa) | meus.filter(pagamento__despesa=despesa),
        **partes_da_conta(despesa),
        "pode_excluir": not pagamentos and not despesa.comprovante_set.exists(),
    }
    return render(request, "despesas/detalhe.html", contexto)


@FORMULARIO
def editar(request, pk: int):
    despesa = _obter(request, pk)
    inicial = {campo: getattr(despesa, campo) for campo in servicos.CAMPOS}
    form = DespesaForm(request.POST or None, usuario=request.user, initial=inicial, editando=True)
    if form.is_valid():
        try:
            servicos.editar(request.user, pk, form.cleaned_data, ip_de(request))
        except OperacaoInvalida as erro:
            messages.error(request, str(erro))
        else:
            messages.success(request, "Alteração salva.")
        return redirect("despesas:detalhe", pk)
    contexto = {"form": form, "titulo": "Editar despesa", "item": despesa}
    return render(request, "despesas/formulario.html", contexto)


@FORMULARIO
def pagar(request, pk: int):
    despesa = _obter(request, pk)
    if despesa.restante == 0:
        messages.info(request, "Esta despesa não tem valor pendente.")
        return redirect("despesas:detalhe", pk)
    inicial = {
        "valor": despesa.restante, "data": hoje(), "forma": despesa.forma,
    }  # fmt: skip
    form = PagarForm(
        request.POST or None, usuario=request.user, initial=inicial, restante=despesa.restante
    )
    if form.is_valid():
        try:
            servicos.pagar(request.user, pk, ip=ip_de(request), **form.cleaned_data)
        except OperacaoRepetida:
            messages.info(request, REPETIDA)
        except OperacaoInvalida as erro:
            messages.error(request, str(erro))
        else:
            messages.success(request, "Pagamento registrado.")
            avisar_se_anterior(request, form.cleaned_data["data"])
        return redirect("despesas:detalhe", pk)
    return render(request, "despesas/pagar.html", {"form": form, "item": despesa})


@FORMULARIO
def cancelar(request, pk: int):
    despesa = _obter(request, pk)
    voltar = reverse("despesas:detalhe", args=[pk])
    texto = "A despesa continua no histórico como cancelada."
    if despesa.realizado:
        texto += " Os pagamentos registrados serão estornados e o valor volta ao saldo."
    return confirmar(
        request, titulo=f"Cancelar “{despesa.descricao}”?", texto=texto, botao="Cancelar despesa",
        voltar=voltar, destino=voltar, sucesso="Despesa cancelada.",
        executar=lambda: servicos.cancelar(request.user, pk, ip_de(request)),
    )  # fmt: skip


@FORMULARIO
def excluir(request, pk: int):
    despesa = _obter(request, pk)
    return confirmar(
        request, titulo=f"Excluir “{despesa.descricao}”?",
        texto="Ela ainda não teve movimentação e será apagada da lista.", botao="Excluir despesa",
        voltar=reverse("despesas:detalhe", args=[pk]), destino=reverse("despesas:lista"),
        sucesso="Despesa excluída.",
        executar=lambda: servicos.excluir(request.user, pk, ip_de(request)),
    )  # fmt: skip


@FORMULARIO
def estornar(request, pk: int):
    pagamento = obter_do_usuario(Pagamento, request.user, pk=pk)
    voltar = reverse("despesas:detalhe", args=[pagamento.despesa_id])
    return confirmar(
        request, titulo="Estornar este pagamento?",
        texto="O valor volta ao saldo e a conta fica pendente. O registro continua no histórico.",
        botao="Estornar pagamento", voltar=voltar, destino=voltar, sucesso="Pagamento estornado.",
        executar=lambda: servicos.estornar_pagamento(request.user, pk, ip_de(request)),
    )  # fmt: skip
