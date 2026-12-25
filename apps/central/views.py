from contextlib import suppress
from datetime import timedelta

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_not_required
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from apps.assinaturas.mercadopago import Indisponivel
from apps.assinaturas.views import EmailDoPagadorForm
from apps.caixa.servicos import OperacaoInvalida
from apps.central import painel, servicos
from apps.central.models import LigacaoCentral
from apps.contas.forms import DICA_SENHA, NovaSenhaMixin, campo_de_senha
from apps.contas.servicos import EmailEmUso
from apps.contas.views import iniciar_sessao
from apps.nucleo.acoes import confirmar, ip_de

FORA_DO_AR = "Não foi possível confirmar agora e nada foi cobrado. Tente de novo em alguns minutos."
ENTRE_CONFERENCIAS = timedelta(seconds=30)


class AtivarForm(NovaSenhaMixin):
    nome = forms.CharField(
        label="Como quer ser chamado",
        max_length=80,
        widget=forms.TextInput(attrs={"autocomplete": "name"}),
    )
    senha = campo_de_senha("Senha", nova=True, ajuda=DICA_SENHA)
    senha_repetida = campo_de_senha("Repita a senha", nova=True)


def _ligacao(request):
    ligacao = servicos.ligacao_de(request.user) if settings.CENTRAL_LIGADA else None
    if ligacao is None:
        raise Http404
    return ligacao


def _tela(request, form=None, status=200):
    contexto = {
        "situacao": servicos.situacao_de(request.user),
        "form": form or EmailDoPagadorForm(initial={"email": request.user.email}),
    }
    return render(request, "central/plano.html", contexto, status=status)


@require_safe
def plano(request):
    _ligacao(request)
    return _tela(request)


@require_POST
def pagar(request):
    ligacao, situacao = _ligacao(request), servicos.situacao_de(request.user)
    if not situacao or not situacao.pode_pagar:
        return redirect("central:plano")
    form = EmailDoPagadorForm(request.POST)
    if not form.is_valid():
        return _tela(request, form, status=422)
    volta = request.build_absolute_uri(reverse("central:plano"))
    try:
        pagina = painel.pagar(ligacao, situacao.plano, form.cleaned_data["email"], volta)
    except Indisponivel:
        messages.error(request, FORA_DO_AR)
        return redirect("central:plano")
    if not pagina:
        messages.info(request, "Não há nada a pagar agora.")
        return redirect("central:plano")
    return render(request, "assinaturas/ir_pagar.html", {"pagina": pagina, "voltar": volta})


@require_POST
def conferir(request):
    ligacao, situacao = _ligacao(request), servicos.situacao_de(request.user)
    if situacao and timezone.now() - situacao.recebida_em < ENTRE_CONFERENCIAS:
        messages.error(request, "Acabamos de conferir. Espere meio minuto e tente de novo.")
        return redirect("central:plano")
    try:
        servicos.atualizar(ligacao)
    except Indisponivel:
        messages.error(request, FORA_DO_AR)
    else:
        messages.success(request, "Conferido. A situação atual está abaixo.")
    return redirect("central:plano")


@require_http_methods(["GET", "HEAD", "POST"])
def cancelar(request):
    ligacao = _ligacao(request)

    def executar():
        try:
            painel.cancelar(ligacao)
        except Indisponivel:
            raise OperacaoInvalida(
                "O cancelamento não foi confirmado. A assinatura continua ativa: "
                "tente de novo em alguns minutos."
            ) from None
        with suppress(Indisponivel):  # já está cancelada; a próxima busca atualiza a tela
            servicos.atualizar(ligacao)

    return confirmar(
        request,
        titulo="Cancelar a assinatura",
        texto="Nenhuma cobrança nova será feita. O que já foi pago vale até o fim do prazo e seus "
        "dados continuam guardados.",
        botao="Cancelar a assinatura",
        voltar=reverse("central:plano"),
        destino=reverse("central:plano"),
        executar=executar,
        sucesso="Assinatura cancelada. Nenhuma cobrança nova será feita.",
    )


@login_not_required
@require_http_methods(["GET", "HEAD", "POST"])
def ativar(request, codigo: str):
    if not settings.CENTRAL_LIGADA:
        raise Http404
    try:
        ligacao = servicos.a_ativar(codigo)
    except servicos.AtivacaoInvalida:
        return render(request, "central/link_invalido.html", status=410)
    form = AtivarForm(request.POST or None, initial={"nome": ligacao.nome})
    if form.is_valid():
        dados = form.cleaned_data
        try:
            usuario, codigos = servicos.ativar(
                codigo, dados["nome"], dados["senha"], ip_de(request)
            )
        except servicos.AtivacaoInvalida, EmailEmUso:
            return render(request, "central/link_invalido.html", status=410)
        iniciar_sessao(request, usuario)
        # A rotina busca em até 5 minutos. Sem situação, nada é bloqueado.
        with suppress(Indisponivel):
            servicos.atualizar(LigacaoCentral.objects.get(conta=usuario))
        return render(request, "contas/codigos.html", {"codigos": codigos, "primeiro": True})
    # Resposta 200 também com erro: de 400 em diante o endereço, com o link ainda válido, iria
    # para o registro.
    return render(request, "central/ativar.html", {"form": form, "ligacao": ligacao})
