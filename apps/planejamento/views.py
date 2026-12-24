from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_safe

from apps.caixa.servicos import configuracao
from apps.dominio.datas import somar_meses
from apps.nucleo.acoes import confirmar, ip_de, ler_mes
from apps.nucleo.dono import obter_do_usuario
from apps.planejamento import consultas, servicos
from apps.planejamento.models import AjusteGuardar
from apps.recorrencias.servicos import gerar_pendentes

FORMULARIO = require_http_methods(["GET", "HEAD", "POST"])


def _exigir_saldo(request):
    if configuracao(request.user) is None:
        messages.info(request, "Informe antes o seu saldo.")
        return redirect("caixa:configurar")
    return None


@require_safe
def recebimento(request):
    if resposta := _exigir_saldo(request):
        return resposta
    gerar_pendentes(request.user)
    resumo = servicos.atualizar(request.user)
    contexto = resumo | consultas.ate_o_recebimento(resumo)
    contexto["falta"] = consultas.insuficiencia(resumo)
    return render(request, "planejamento/recebimento.html", contexto)


@require_safe
def mes(request):
    gerar_pendentes(request.user)
    escolhido = ler_mes(request.GET.get("mes", ""))
    contexto = consultas.visao_do_mes(request.user, escolhido) | {
        "mes": escolhido,
        "anterior": somar_meses(escolhido, -1),
        "seguinte": somar_meses(escolhido, 1),
    }
    return render(request, "planejamento/mes.html", contexto)


@require_safe
def guardar(request):
    if resposta := _exigir_saldo(request):
        return resposta
    contexto = servicos.atualizar(request.user)
    ultimo = contexto["ultimo_ajuste"]
    contexto["ajustes"] = contexto["plano"].ajustes.all()[:30]
    contexto["pode_desfazer"] = ultimo and ultimo.motivo != AjusteGuardar.Motivo.DESFEITO
    return render(request, "planejamento/guardar.html", contexto)


def _acao(request, **textos):
    if resposta := _exigir_saldo(request):
        return resposta
    voltar = reverse("planejamento:guardar")
    return confirmar(request, voltar=voltar, destino=voltar, **textos)


@FORMULARIO
def desfazer(request, pk: int):
    obter_do_usuario(AjusteGuardar, request.user, pk=pk)
    return _acao(
        request, titulo="Desfazer o último ajuste?",
        texto="O valor planejado volta ao anterior e fica fixo neste mês. Se ele for maior que a "
        "sobra, o Início mostra em vermelho quanto falta.",
        botao="Desfazer ajuste", sucesso="Ajuste desfeito. O valor ficou fixo neste mês.",
        executar=lambda: servicos.desfazer(request.user, pk, ip_de(request)),
    )  # fmt: skip


@FORMULARIO
def religar(request):
    return _acao(
        request, titulo="Religar o ajuste automático?",
        texto="O valor planejado volta a subir com a sobra e a cair quando faltar.",
        botao="Religar", sucesso="Ajuste automático religado.",
        executar=lambda: servicos.religar(request.user, ip_de(request)),
    )  # fmt: skip


@FORMULARIO
def recalcular(request):
    return _acao(
        request, titulo="Recalcular pela sobra de agora?",
        texto="O valor planejado é refeito com a sobra atual e pode diminuir ou aumentar.",
        botao="Recalcular", sucesso="Valor recalculado.",
        executar=lambda: servicos.recalcular(request.user, ip_de(request)),
    )  # fmt: skip
