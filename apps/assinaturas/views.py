from datetime import timedelta
from functools import wraps

from django import forms
from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from apps.assinaturas import mercadopago, planos, prazos, servicos
from apps.assinaturas.models import PagamentoAssinatura
from apps.caixa.servicos import OperacaoInvalida
from apps.nucleo.acoes import confirmar

FORA_DO_AR = (
    "O Mercado Pago não respondeu como esperado e nada foi cobrado agora. "
    "Tente de novo em alguns minutos."
)
ENTRE_CONFERENCIAS = timedelta(seconds=30)


class EmailDoPagadorForm(forms.Form):
    email = forms.EmailField(
        label="E-mail da sua conta no Mercado Pago",
        max_length=254,
        widget=forms.EmailInput(attrs={"autocomplete": "email", "spellcheck": "false"}),
        help_text="Precisa ser o mesmo e-mail usado no pagamento.",
    )


def _so_quem_paga(view):
    @wraps(view)
    def conferida(request, *args, **kwargs):
        if not prazos.cobra(request.user):
            raise Http404
        return view(request, *args, **kwargs)

    return conferida


def _tela(request, form=None, status=200):
    assinatura = prazos.obter(request.user)
    contexto = {
        "assinatura": assinatura,
        "prazo": prazos.prazo(assinatura),
        "anual_em_vigor": prazos.anual_em_vigor(assinatura),
        "pagamentos": PagamentoAssinatura.objects.filter(usuario=request.user)[:24],
        "form": form or EmailDoPagadorForm(initial={"email": request.user.email}),
        "preco_mensal": planos.preco(planos.MENSAL),
        "preco_anual": planos.preco(planos.ANUAL),
    }
    return render(request, "assinaturas/painel.html", contexto, status=status)


def _ir_pagar(request, criar):
    """Mostra um link comum: um formulário não pode levar para fora do sistema."""
    volta = request.build_absolute_uri(reverse("assinaturas:painel"))
    try:
        pagina = criar(volta)
    except OperacaoInvalida as erro:
        messages.error(request, str(erro))
    except mercadopago.Indisponivel:
        messages.error(request, FORA_DO_AR)
    else:
        return render(request, "assinaturas/ir_pagar.html", {"pagina": pagina, "voltar": volta})
    return redirect("assinaturas:painel")


@require_safe
@_so_quem_paga
def painel(request):
    return _tela(request)


@require_POST
@_so_quem_paga
def mensal(request):
    form = EmailDoPagadorForm(request.POST)
    if not form.is_valid():
        return _tela(request, form, status=422)
    email = form.cleaned_data["email"]
    return _ir_pagar(request, lambda volta: servicos.assinar_mensal(request.user, email, volta))


@require_POST
@_so_quem_paga
def anual(request):
    return _ir_pagar(request, lambda volta: servicos.assinar_anual(request.user, volta))


@require_POST
@_so_quem_paga
def conferir(request):
    ultima = prazos.obter(request.user).conferida_em
    if ultima and timezone.now() - ultima < ENTRE_CONFERENCIAS:
        messages.error(request, "Acabamos de conferir. Espere meio minuto e tente de novo.")
        return redirect("assinaturas:painel")
    try:
        servicos.conferir(request.user)
    except mercadopago.Indisponivel:
        messages.error(request, FORA_DO_AR)
    else:
        messages.success(request, "Conferido com o Mercado Pago. A situação atual está abaixo.")
    return redirect("assinaturas:painel")


@require_http_methods(["GET", "HEAD", "POST"])
@_so_quem_paga
def cancelar(request):
    def executar():
        try:
            if not servicos.encerrar_cobranca(request.user):
                raise OperacaoInvalida("Não há assinatura mensal para cancelar.")
        except mercadopago.Indisponivel:
            raise OperacaoInvalida(
                "O Mercado Pago não confirmou o cancelamento. A assinatura continua ativa: "
                "tente de novo em alguns minutos."
            ) from None

    vence = prazos.prazo(prazos.obter(request.user)).vence
    return confirmar(
        request,
        titulo="Cancelar a assinatura mensal",
        texto=f"Nenhuma cobrança nova será feita. O que já foi pago vale até {vence:%d/%m/%Y} "
        "e seus dados continuam guardados.",
        botao="Cancelar a assinatura",
        voltar=reverse("assinaturas:painel"),
        destino=reverse("assinaturas:painel"),
        executar=executar,
        sucesso="Assinatura cancelada. Nenhuma cobrança nova será feita.",
    )
