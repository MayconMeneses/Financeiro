from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_safe

from apps.caixa.servicos import OperacaoInvalida, OperacaoRepetida
from apps.despesas.models import Despesa
from apps.dominio.dinheiro import escrever_reais
from apps.nucleo.acoes import confirmar, ip_de
from apps.nucleo.dono import obter_do_usuario
from apps.painel.resumo import resumir
from apps.reservas.views import sem_saldo
from apps.sobras import servicos
from apps.sobras.consultas import sobras
from apps.sobras.forms import DestinarForm
from apps.sobras.models import Destinacao

FORMULARIO = require_http_methods(["GET", "HEAD", "POST"])


@require_safe
def lista(request):
    if resposta := sem_saldo(request):
        return resposta
    todas = sobras(request.user)
    livre = resumir(request.user)["livre"].total
    pendentes = [s for s in todas if not s.destinacao]
    contexto = {
        "livre": livre,
        "pendentes": pendentes,
        "destinadas": [s for s in todas if s.destinacao],
        "desfeitas": Destinacao.objects.do_usuario(request.user)
        .exclude(desfeita_em=None)
        .select_related("despesa", "alocacao__cofre", "evento__investimento")[:20],
        "total": sum(s.economia for s in todas),
        "a_destinar": sum(s.economia for s in pendentes),
        "disponivel": max(0, min(livre, sum(s.economia for s in pendentes))),
    }
    return render(request, "sobras/lista.html", contexto)


@FORMULARIO
def destinar(request, pk: int):
    obter_do_usuario(Despesa, request.user, pk=pk)
    if resposta := sem_saldo(request):
        return resposta
    despesa = Despesa.objects.do_usuario(request.user).com_total().filter(pk=pk).first()
    if despesa is None:
        raise Http404
    if not despesa.economia or despesa.destinacoes.filter(desfeita_em=None).exists():
        messages.info(request, "Esta conta não tem economia para destinar.")
        return redirect("sobras:lista")
    livre = resumir(request.user)["livre"].total
    inicial = {"valor": max(0, min(despesa.economia, livre)) or None}
    form = DestinarForm(request.POST or None, usuario=request.user, initial=inicial)
    if form.is_valid():
        try:
            servicos.destinar(request.user, pk, ip=ip_de(request), **form.cleaned_data)
        except OperacaoRepetida:
            messages.info(request, "Esta operação já tinha sido registrada. Nada foi duplicado.")
            return redirect("sobras:lista")
        except OperacaoInvalida as erro:
            form.add_error("valor", str(erro))
        else:
            messages.success(request, "Destino gravado.")
            return redirect("sobras:lista")
    contexto = {
        "form": form,
        "titulo": f"Destinar a economia de “{despesa.descricao}”",
        "explicacao": f"Você economizou {escrever_reais(despesa.economia)}. Cada economia recebe "
        "um destino só. O que passar do valor escolhido continua livre.",
        "voltar": reverse("sobras:lista"),
        "botao": "Aprovar destino",
    }
    if livre <= 0:
        contexto |= {
            "aviso": "As contas já usam todo o saldo, então essa economia não está disponível.",
            "aviso_url": reverse("planejamento:recebimento"), "aviso_link": "Ver o que falta",
        }  # fmt: skip
    return render(request, "nucleo/pagina_formulario.html", contexto)


def _decidir(request, pk: int, acao, **textos):
    destinacao = obter_do_usuario(Destinacao, request.user, pk=pk)
    lista_ = reverse("sobras:lista")
    return confirmar(
        request, voltar=lista_, destino=lista_, executar=lambda: acao(request.user, pk),
        **{c: t.format(destino=destinacao.destino) for c, t in textos.items()},
    )  # fmt: skip


@FORMULARIO
def desfazer(request, pk: int):
    return _decidir(
        request, pk, lambda u, d: servicos.desfazer(u, d, ip_de(request)),
        titulo="Desfazer este destino?",
        texto="O valor sai de {destino}, volta a ser livre, e a economia pode receber outro "
        "destino. Se estava fora do saldo, a aplicação é estornada.",
        botao="Desfazer destino", sucesso="Destino desfeito.",
    )  # fmt: skip


@FORMULARIO
def devolver(request, pk: int):
    return _decidir(
        request, pk, lambda u, d: servicos.ajustar(u, d, devolver=True, ip=ip_de(request)),
        titulo="Devolver o que passou da economia?",
        texto="A diferença sai de {destino} e volta a ser livre. Se estava fora do saldo, isso "
        "registra um resgate de hoje: faça também a transferência no banco.",
        botao="Devolver a diferença", sucesso="Diferença devolvida.",
    )  # fmt: skip


@FORMULARIO
def manter(request, pk: int):
    return _decidir(
        request, pk, lambda u, d: servicos.ajustar(u, d, devolver=False, ip=ip_de(request)),
        titulo="Manter o valor guardado?",
        texto="A diferença continua em {destino} como um valor comum, sem contar como economia.",
        botao="Manter guardado", sucesso="Valor mantido.",
    )  # fmt: skip
