from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_safe

from apps.caixa.servicos import OperacaoInvalida, OperacaoRepetida
from apps.dominio.dinheiro import escrever_reais
from apps.investimentos import servicos
from apps.investimentos.forms import EventoForm, InvestimentoForm, NovoInvestimentoForm
from apps.investimentos.models import EventoInvestimento, Investimento
from apps.nucleo.acoes import confirmar, ip_de
from apps.nucleo.dono import obter_do_usuario
from apps.reservas.consultas import virtual
from apps.reservas.views import sem_saldo

FORMULARIO = require_http_methods(["GET", "HEAD", "POST"])
PAGINA = "nucleo/pagina_formulario.html"
Tipo = EventoInvestimento.Tipo


def _registrar(request, form, acao, sucesso: str) -> bool:
    """Executa, avisa e devolve se há o que mostrar em outra tela.

    Passar da sobra pede confirmação no próprio formulário.
    """
    try:
        acao()
    except OperacaoRepetida:
        messages.info(request, "Esta operação já tinha sido registrada. Nada foi duplicado.")
        return True
    except servicos.AcimaDaSobra as erro:
        form.pedir_ciente()
        form.add_error("valor", str(erro))
    except OperacaoInvalida as erro:
        form.add_error(None, str(erro))
    else:
        messages.success(request, sucesso)
        return True
    return False


@require_safe
def lista(request):
    todos = Investimento.objects.do_usuario(request.user).select_related("cofre")
    todos = list(todos.prefetch_related("eventos"))
    ativos = [i for i in todos if not i.encerrado_em]
    contexto = {
        "ativos": ativos,
        "encerrados": [i for i in todos if i.encerrado_em],
        "total": sum(i.saldo for i in ativos),
        "resgatavel": sum(i.saldo for i in ativos if i.liquidez == Investimento.Liquidez.IMEDIATA),
        "sem_liquidez": sum(i.saldo for i in ativos if not i.liquidez),
    }
    return render(request, "investimentos/lista.html", contexto)


@FORMULARIO
def novo(request):
    if resposta := sem_saldo(request):
        return resposta
    form = NovoInvestimentoForm(request.POST or None, usuario=request.user)
    if form.is_valid():
        d = form.cleaned_data
        if _registrar(request, form, lambda: servicos.criar(
            request.user, {c: d[c] for c in servicos.CAMPOS}, chave=d["chave"],
            ja_existia=d["ja_existia"] == "sim", valor=d["valor"], data=d["data"],
            forma=d["forma"], do_reservado=bool(d["do_reservado"] and d["cofre"]),
            ciente=d.get("ciente", False), ip=ip_de(request),
        ), "Investimento cadastrado."):  # fmt: skip
            return redirect("investimentos:lista")
    contexto = {
        "form": form, "titulo": "Nova caixinha ou investimento", "botao": "Cadastrar",
        "voltar": reverse("investimentos:lista"),
        "explicacao": "Registre o que você já fez no banco. O sistema não move dinheiro nem "
        "calcula rendimentos.",
    }  # fmt: skip
    return render(request, PAGINA, contexto)


@require_safe
def detalhe(request, pk: int):
    investimento = obter_do_usuario(Investimento, request.user, pk=pk)
    return render(request, "investimentos/detalhe.html", {"i": investimento})


@FORMULARIO
def editar(request, pk: int):
    investimento = obter_do_usuario(Investimento, request.user, pk=pk)
    inicial = {c: getattr(investimento, c) for c in servicos.CAMPOS}
    form = InvestimentoForm(request.POST or None, usuario=request.user, initial=inicial)
    if form.is_valid() and _registrar(
        request,
        form,
        lambda: servicos.editar(request.user, pk, form.cleaned_data, ip_de(request)),
        "Investimento alterado.",
    ):
        return redirect("investimentos:detalhe", pk=pk)
    voltar = reverse("investimentos:detalhe", args=[pk])
    contexto = {"form": form, "titulo": f"Editar {investimento}", "voltar": voltar}
    return render(request, PAGINA, contexto)


def _evento(request, pk: int, tipo: str, titulo: str, explicacao: str):
    investimento = obter_do_usuario(Investimento, request.user, pk=pk)
    reservado = virtual(investimento.cofre) if investimento.cofre else 0
    form = EventoForm(
        request.POST or None, usuario=request.user, tipo=tipo, investimento=investimento,
        reservado=reservado,
    )  # fmt: skip
    if form.is_valid() and _registrar(request, form, lambda: servicos.registrar_evento(
        request.user, pk, tipo, ip=ip_de(request), **form.cleaned_data
    ), "Registro gravado."):  # fmt: skip
        return redirect("investimentos:detalhe", pk=pk)
    contexto = {
        "form": form, "titulo": f"{titulo}: {investimento}", "botao": "Gravar",
        "explicacao": f"Saldo informado: {escrever_reais(investimento.saldo)}. {explicacao}",
        "voltar": reverse("investimentos:detalhe", args=[pk]),
    }  # fmt: skip
    return render(request, PAGINA, contexto)


@FORMULARIO
def aplicar(request, pk: int):
    return _evento(request, pk, Tipo.APLICACAO, "Aplicar", "O valor sai do seu saldo.")


@FORMULARIO
def resgatar(request, pk: int):
    return _evento(request, pk, Tipo.RESGATE, "Resgatar", "O valor volta para o seu saldo.")


@FORMULARIO
def render_(request, pk: int):
    texto = "Informe só o que o banco creditou. O saldo da conta não muda."
    return _evento(request, pk, Tipo.RENDIMENTO, "Rendimento", texto)


@FORMULARIO
def atualizar(request, pk: int):
    texto = "Copie o saldo do aplicativo do banco. A diferença fica no histórico."
    return _evento(request, pk, Tipo.ATUALIZACAO, "Atualizar saldo", texto)


@FORMULARIO
def estornar(request, pk: int):
    evento = obter_do_usuario(EventoInvestimento, request.user, pk=pk)
    voltar = reverse("investimentos:detalhe", args=[evento.investimento_id])
    return confirmar(
        request, titulo="Estornar este registro?",
        texto="Ele deixa de contar no investimento. Se mexeu no saldo ou em um valor reservado, "
        "isso também é desfeito. O histórico continua.",
        botao="Estornar", voltar=voltar, destino=voltar, sucesso="Registro estornado.",
        executar=lambda: servicos.estornar(request.user, pk, ip_de(request)),
    )  # fmt: skip


@FORMULARIO
def encerrar(request, pk: int):
    investimento = obter_do_usuario(Investimento, request.user, pk=pk)
    voltar = reverse("investimentos:detalhe", args=[pk])
    return confirmar(
        request, titulo=f"Encerrar “{investimento}”?",
        texto="Use quando não houver mais dinheiro nele. O histórico continua guardado.",
        botao="Encerrar", voltar=voltar, destino=reverse("investimentos:lista"),
        sucesso="Investimento encerrado.",
        executar=lambda: servicos.encerrar(request.user, pk, ip_de(request)),
    )  # fmt: skip
