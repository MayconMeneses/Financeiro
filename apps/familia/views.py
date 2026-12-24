from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_safe

from apps.caixa.servicos import OperacaoInvalida, OperacaoRepetida
from apps.cartoes.models import Compra
from apps.despesas.models import Despesa
from apps.familia import servicos
from apps.familia.consultas import divisoes_de
from apps.familia.forms import DividirForm, PagaPorForm, PessoaForm, ReembolsoForm
from apps.familia.models import Divisao, Pessoa, Reembolso
from apps.nucleo.acoes import avisar_se_anterior, confirmar, ip_de
from apps.nucleo.dono import obter_do_usuario
from apps.nucleo.tempo import hoje

FORMULARIO = require_http_methods(["GET", "HEAD", "POST"])
PAGINA = "nucleo/pagina_formulario.html"
REPETIDA = "Este formulário já tinha sido gravado. Nada foi duplicado."


def _sem_pessoa(usuario) -> dict:
    if Pessoa.objects.do_usuario(usuario).filter(arquivada=False).exists():
        return {}
    return {
        "aviso": "Cadastre antes a pessoa.",
        "aviso_url": reverse("familia:pessoa_nova"),
        "aviso_link": "Nova pessoa",
    }


@require_safe
def painel(request):
    todas = divisoes_de(request.user)
    devidas = Despesa.objects.do_usuario(request.user).com_total()
    devidas = devidas.filter(divisoes__quem_pagou="pessoa", cancelada_em=None)
    devidas = devidas.prefetch_related("divisoes__pessoa")
    a_receber = [d for d in todas if d.pendente]
    devo = [(d, d.divisoes.all()[0].pessoa) for d in devidas if d.restante]
    contexto = {
        "a_receber": a_receber,
        "total_a_receber": sum(d.pendente for d in a_receber),
        "recebidos": [d for d in todas if d.recebido and not d.pendente][:20],
        "devo": devo,
        "total_devo": sum(d.restante for d, _ in devo),
        "pessoas": Pessoa.objects.do_usuario(request.user),
    }
    return render(request, "familia/painel.html", contexto)


def _formulario_da_pessoa(request, pessoa: Pessoa | None):
    inicial = {"nome": pessoa.nome, "arquivada": pessoa.arquivada} if pessoa else {}
    form = PessoaForm(
        request.POST or None, usuario=request.user, initial=inicial, editando=pessoa is not None
    )
    if form.is_valid():
        dados = form.cleaned_data
        try:
            servicos.salvar_pessoa(
                request.user, pessoa.pk if pessoa else None, nome=dados["nome"],
                arquivada=dados.get("arquivada", False), ip=ip_de(request),
            )  # fmt: skip
        except OperacaoInvalida as erro:
            form.add_error("nome", str(erro))
        else:
            messages.success(request, "Pessoa gravada.")
            return redirect("familia:painel")
    titulo = f"Editar {pessoa}" if pessoa else "Nova pessoa"
    contexto = {"form": form, "titulo": titulo, "voltar": reverse("familia:painel")}
    return render(request, PAGINA, contexto)


@FORMULARIO
def pessoa_nova(request):
    return _formulario_da_pessoa(request, None)


@FORMULARIO
def pessoa_editar(request, pk: int):
    return _formulario_da_pessoa(request, obter_do_usuario(Pessoa, request.user, pk=pk))


def _dividir(request, alvo: str, conta, voltar: str):
    form = DividirForm(request.POST or None, usuario=request.user)
    if form.is_valid():
        try:
            servicos.dividir(
                request.user, alvo, conta.pk, pessoa=form.cleaned_data["pessoa"],
                valor=form.cleaned_data["valor"], ip=ip_de(request),
            )  # fmt: skip
        except OperacaoInvalida as erro:
            form.add_error("valor", str(erro))
        else:
            messages.success(request, "Divisão gravada. O valor a receber não conta como dinheiro.")
            return redirect(voltar)
    contexto = {
        "form": form,
        "titulo": f"Dividir “{conta.descricao}”",
        "explicacao": "Informe quanto cabe à outra pessoa. A conta inteira continua sendo sua até "
        "o reembolso entrar. Repetir a mesma pessoa corrige o valor dela.",
        "voltar": voltar,
        "botao": "Gravar divisão",
    }
    return render(request, PAGINA, contexto | _sem_pessoa(request.user))


@FORMULARIO
def dividir_despesa(request, pk: int):
    conta = obter_do_usuario(Despesa, request.user, pk=pk)
    return _dividir(request, "despesa", conta, reverse("despesas:detalhe", args=[pk]))


@FORMULARIO
def dividir_compra(request, pk: int):
    conta = obter_do_usuario(Compra, request.user, pk=pk)
    return _dividir(request, "compra", conta, reverse("cartoes:compra", args=[pk]))


@FORMULARIO
def paga_por(request):
    inicial = {"vencimento": hoje()}
    form = PagaPorForm(request.POST or None, usuario=request.user, initial=inicial)
    if form.is_valid():
        dados = form.cleaned_data | {"tipo": "variavel"}
        try:
            despesa = servicos.registrar_paga_por(
                request.user, dados, pessoa=dados["pessoa"], total=dados["total"],
                chave=dados["chave"], ip=ip_de(request),
            )  # fmt: skip
        except OperacaoInvalida as erro:
            form.add_error("previsto", str(erro))
        except OperacaoRepetida:
            messages.info(request, REPETIDA)
            return redirect("familia:painel")
        else:
            messages.success(request, "Conta registrada. O saldo só muda quando você acertar.")
            return redirect("despesas:detalhe", despesa.pk)
    contexto = {
        "form": form,
        "titulo": "Conta paga por outra pessoa",
        "explicacao": "Só a sua parte vira uma conta a pagar.",
        "voltar": reverse("familia:painel"),
    }
    return render(request, PAGINA, contexto | _sem_pessoa(request.user))


@require_safe
def divisao(request, pk: int):
    registro = obter_do_usuario(Divisao, request.user, pk=pk)
    reembolsos = list(registro.reembolsos.select_related("movimento"))
    contexto = {
        "item": registro,
        "rota_da_conta": "despesas:detalhe" if registro.despesa_id else "cartoes:compra",
        "reembolsos": reembolsos,
        "comprovantes": request.user.comprovante_set.filter(reembolso__divisao=registro),
    }
    return render(request, "familia/divisao.html", contexto)


@FORMULARIO
def receber(request, pk: int):
    registro = obter_do_usuario(Divisao, request.user, pk=pk)
    if not registro.pendente:
        messages.info(request, "Não há valor a receber nesta divisão.")
        return redirect("familia:divisao", pk)
    inicial = {"valor": registro.pendente, "data": hoje(), "forma": "pix"}
    form = ReembolsoForm(request.POST or None, usuario=request.user, initial=inicial)
    if form.is_valid():
        try:
            servicos.receber(request.user, pk, ip=ip_de(request), **form.cleaned_data)
        except OperacaoInvalida as erro:
            form.add_error("valor", str(erro))
        except OperacaoRepetida:
            messages.info(request, REPETIDA)
            return redirect("familia:divisao", pk)
        else:
            messages.success(request, "Reembolso registrado. O saldo aumentou.")
            avisar_se_anterior(request, form.cleaned_data["data"])
            return redirect("familia:divisao", pk)
    contexto = {
        "form": form,
        "titulo": f"Reembolso de {registro.pessoa}",
        "explicacao": "Entra no saldo e reduz o valor a receber. Não conta como receita.",
        "voltar": reverse("familia:divisao", args=[pk]),
        "botao": "Registrar reembolso",
    }
    return render(request, PAGINA, contexto)


@FORMULARIO
def remover(request, pk: int):
    registro = obter_do_usuario(Divisao, request.user, pk=pk)
    return confirmar(
        request, titulo=f"Remover a parte de {registro.pessoa}?",
        texto="A conta volta a ser só sua. O valor a receber deixa de existir.",
        botao="Remover divisão", voltar=reverse("familia:divisao", args=[pk]),
        destino=reverse("familia:painel"), sucesso="Divisão removida.",
        executar=lambda: servicos.remover(request.user, pk, ip_de(request)),
    )  # fmt: skip


@FORMULARIO
def estornar(request, pk: int):
    reembolso = obter_do_usuario(Reembolso, request.user, pk=pk)
    voltar = reverse("familia:divisao", args=[reembolso.divisao_id])
    return confirmar(
        request, titulo="Estornar este reembolso?",
        texto="O valor sai do saldo e volta a ficar pendente. O registro continua no histórico.",
        botao="Estornar reembolso", voltar=voltar, destino=voltar, sucesso="Reembolso estornado.",
        executar=lambda: servicos.estornar_reembolso(request.user, pk, ip_de(request)),
    )  # fmt: skip
