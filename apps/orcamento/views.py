from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_safe

from apps.alertas.consultas import preferencias
from apps.caixa.servicos import OperacaoInvalida, configuracao
from apps.categorias.models import Categoria
from apps.dominio.datas import somar_meses
from apps.nucleo.acoes import ip_de, ler_mes
from apps.nucleo.dono import obter_do_usuario
from apps.nucleo.tempo import hoje
from apps.orcamento import consultas, servicos
from apps.orcamento.forms import OrcamentoForm

FORMULARIO = require_http_methods(["GET", "HEAD", "POST"])


def _categoria(request, pk: int) -> Categoria:
    categoria = obter_do_usuario(Categoria, request.user, pk=pk)
    if categoria.natureza != "despesa":
        raise Http404
    return categoria


@require_safe
def mostrar(request):
    atual = hoje().replace(day=1)
    mes = ler_mes(request.GET.get("mes", ""))
    itens = consultas.quadro(request.user, mes)
    com = [i for i in itens if i.linha.orcado is not None]
    sem = [i for i in itens if i.linha.orcado is None]
    usadas = [i.categoria.pk for i in itens]
    livres = Categoria.objects.do_usuario(request.user).filter(natureza="despesa", arquivada=False)
    contexto = {
        "mes": mes,
        "anterior": somar_meses(mes, -1),
        "seguinte": somar_meses(mes, 1),
        "passado": mes < atual,
        "corrente": mes == atual,
        "itens": com,
        "sem_orcamento": sem,
        "outras": livres.exclude(pk__in=usadas).select_related("pai").order_by("nome"),
        "orcado": sum(i.linha.orcado or 0 for i in com),
        "usado": sum(i.linha.gasto.usado for i in com),
        "restante": sum(i.linha.restante for i in com),
        "excesso": sum(i.linha.excesso for i in com),
        "economia": sum(i.linha.gasto.economia for i in itens),
        "aviso_em": preferencias(request.user).percentual_orcamento,
    }
    return render(request, "orcamento/quadro.html", contexto)


@FORMULARIO
def definir(request, pk: int):
    categoria = _categoria(request, pk)
    if configuracao(request.user) is None:
        messages.info(request, "Informe antes o seu saldo.")
        return redirect("caixa:configurar")
    mes = max(ler_mes(request.GET.get("mes", "")), hoje().replace(day=1))
    inicial = {
        "valor": consultas.vigentes(request.user, mes).get(pk),
        "mes": mes.isoformat(),
    }
    form = OrcamentoForm(request.POST or None, usuario=request.user, initial=inicial)
    voltar = f"{reverse('orcamento:quadro')}?mes={mes:%Y-%m}"
    if form.is_valid():
        dados = form.cleaned_data
        try:
            servicos.definir(
                request.user, categoria, mes=dados["mes"], valor=dados["valor"],
                so_este_mes=dados["so_este_mes"], ip=ip_de(request),
            )  # fmt: skip
        except OperacaoInvalida as erro:
            form.add_error("mes", str(erro))
        else:
            messages.success(request, f"Orçamento de {categoria} gravado.")
            return redirect(f"{reverse('orcamento:quadro')}?mes={dados['mes']:%Y-%m}")
    versoes = categoria.orcamentos.order_by("-id")[:20]
    contexto = {"form": form, "categoria": categoria, "voltar": voltar, "versoes": versoes}
    return render(request, "orcamento/definir.html", contexto)


@FORMULARIO
def remanejar(request, pk: int):
    """Mostra a sugestão; só grava depois da aprovação."""
    categoria = _categoria(request, pk)
    if request.method == "POST":
        try:
            servicos.aplicar_sugestao(
                request.user, categoria, visto=request.POST.get("visto", ""), ip=ip_de(request)
            )
        except OperacaoInvalida as erro:
            messages.error(request, str(erro))
            return redirect("orcamento:remanejar", pk)
        messages.success(request, "Orçamento remanejado só neste mês.")
        return redirect("orcamento:quadro")
    itens = consultas.quadro(request.user, hoje())
    cortes = servicos.sugerir(itens, pk)
    excesso = next((i.linha.excesso for i in itens if i.categoria.pk == pk), 0)
    contexto = {
        "categoria": categoria,
        "excesso": excesso,
        "cortes": [(i, corte, (i.linha.orcado or 0) - corte) for i, corte in cortes],
        "faltam": excesso - sum(corte for _, corte in cortes),
        "visto": servicos.assinatura(cortes),
    }
    return render(request, "orcamento/remanejar.html", contexto)
