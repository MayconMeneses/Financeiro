from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_safe

from apps.caixa.servicos import OperacaoInvalida, OperacaoRepetida
from apps.categorias.models import Categoria
from apps.dominio.calculos import Situacao
from apps.nucleo.acoes import avisar_se_anterior, confirmar, filtrar, ip_de
from apps.nucleo.dono import obter_do_usuario
from apps.nucleo.tempo import hoje
from apps.receitas import servicos
from apps.receitas.forms import ReceberForm, ReceitaForm
from apps.receitas.models import Recebimento, Receita

FORMULARIO = require_http_methods(["GET", "HEAD", "POST"])
SITUACOES = (Situacao.PREVISTA, Situacao.PARCIAL, Situacao.RECEBIDA, Situacao.CANCELADA)
REPETIDA = "Este formulário já tinha sido gravado. Nada foi duplicado."


def _obter(request, pk: int) -> Receita:
    obter_do_usuario(Receita, request.user, pk=pk)
    return Receita.objects.do_usuario(request.user).com_total().get(pk=pk)


@require_safe
def lista(request):
    minhas = Receita.objects.do_usuario(request.user).com_total()
    contexto = filtrar(request, minhas, "data_prevista", SITUACOES)
    contexto["categorias"] = Categoria.objects.do_usuario(request.user).filter(natureza="receita")
    contexto["renda_sugerida"] = servicos.renda_sugerida(request.user)
    return render(request, "receitas/lista.html", contexto)


@FORMULARIO
def nova(request):
    form = ReceitaForm(
        request.POST or None, usuario=request.user, initial={"data_prevista": hoje()}
    )
    if form.is_valid():
        dados = form.cleaned_data
        recebida = None
        if dados["recebida"]:
            recebida = {
                "valor": dados["previsto"],
                "data": dados["data_prevista"],
                "forma": "outro",
            }
        try:
            receita = servicos.criar(
                request.user, dados, chave=dados["chave"], recebida=recebida, ip=ip_de(request)
            )
        except OperacaoRepetida:
            messages.info(request, REPETIDA)
            return redirect("receitas:lista")
        messages.success(request, "Receita recebida." if recebida else "Receita prevista gravada.")
        if recebida:
            avisar_se_anterior(request, dados["data_prevista"])
        return redirect("receitas:detalhe", receita.pk)
    return render(request, "receitas/formulario.html", {"form": form, "titulo": "Nova receita"})


@require_safe
def detalhe(request, pk: int):
    receita = _obter(request, pk)
    return render(request, "receitas/detalhe.html", _contexto(receita))


def _contexto(receita: Receita) -> dict:
    recebimentos = list(receita.recebimentos.select_related("movimento"))
    return {
        "item": receita,
        "recebimentos": recebimentos,
        "comprovantes": receita.usuario.comprovante_set.filter(receita=receita)
        | receita.usuario.comprovante_set.filter(recebimento__receita=receita),
        "pode_excluir": not recebimentos and not receita.comprovante_set.exists(),
    }


@FORMULARIO
def editar(request, pk: int):
    receita = _obter(request, pk)
    inicial = {campo: getattr(receita, campo) for campo in servicos.CAMPOS}
    form = ReceitaForm(request.POST or None, usuario=request.user, initial=inicial, editando=True)
    if form.is_valid():
        try:
            servicos.editar(request.user, pk, form.cleaned_data, ip_de(request))
        except OperacaoInvalida as erro:
            messages.error(request, str(erro))
        else:
            messages.success(request, "Alteração salva.")
        return redirect("receitas:detalhe", pk)
    contexto = {"form": form, "titulo": "Editar receita", "item": receita}
    return render(request, "receitas/formulario.html", contexto)


@FORMULARIO
def receber(request, pk: int):
    receita = _obter(request, pk)
    if receita.restante == 0:
        messages.info(request, "Esta receita não tem valor a receber.")
        return redirect("receitas:detalhe", pk)
    inicial = {"valor": receita.restante, "data": hoje(), "forma": "pix"}
    form = ReceberForm(
        request.POST or None, usuario=request.user, initial=inicial, restante=receita.restante
    )
    if form.is_valid():
        try:
            servicos.receber(request.user, pk, ip=ip_de(request), **form.cleaned_data)
        except OperacaoRepetida:
            messages.info(request, REPETIDA)
        except OperacaoInvalida as erro:
            messages.error(request, str(erro))
        else:
            messages.success(request, "Recebimento registrado.")
            avisar_se_anterior(request, form.cleaned_data["data"])
        return redirect("receitas:detalhe", pk)
    return render(request, "receitas/receber.html", {"form": form, "item": receita})


@FORMULARIO
def cancelar(request, pk: int):
    receita = _obter(request, pk)
    voltar = reverse("receitas:detalhe", args=[pk])
    texto = "A receita continua no histórico como cancelada."
    if receita.realizado:
        texto += " Os recebimentos registrados serão estornados e sairão do saldo."
    return confirmar(
        request, titulo=f"Cancelar “{receita.descricao}”?", texto=texto, botao="Cancelar receita",
        voltar=voltar, destino=voltar, sucesso="Receita cancelada.",
        executar=lambda: servicos.cancelar(request.user, pk, ip_de(request)),
    )  # fmt: skip


@FORMULARIO
def excluir(request, pk: int):
    receita = _obter(request, pk)
    return confirmar(
        request, titulo=f"Excluir “{receita.descricao}”?",
        texto="Ela ainda não teve movimentação e será apagada da lista.", botao="Excluir receita",
        voltar=reverse("receitas:detalhe", args=[pk]), destino=reverse("receitas:lista"),
        sucesso="Receita excluída.",
        executar=lambda: servicos.excluir(request.user, pk, ip_de(request)),
    )  # fmt: skip


@FORMULARIO
def estornar(request, pk: int):
    recebimento = obter_do_usuario(Recebimento, request.user, pk=pk)
    voltar = reverse("receitas:detalhe", args=[recebimento.receita_id])
    return confirmar(
        request, titulo="Estornar este recebimento?",
        texto="O valor sai do saldo e volta a ficar previsto. O registro permanece no histórico.",
        botao="Estornar recebimento", voltar=voltar, destino=voltar,
        sucesso="Recebimento estornado.",
        executar=lambda: servicos.estornar_recebimento(request.user, pk, ip_de(request)),
    )  # fmt: skip
