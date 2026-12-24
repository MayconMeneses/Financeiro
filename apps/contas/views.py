from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_not_required
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from apps.auditoria.models import Evento
from apps.auditoria.servicos import registrar
from apps.contas import servicos
from apps.contas.confirmacao import aviso_de_espera, confirmar_senha
from apps.contas.forms import (
    CadastroForm,
    EntrarForm,
    RecuperarForm,
    SenhaAtualForm,
    TrocarSenhaForm,
)
from apps.contas.limites import TentativasEmExcesso, liberar, reservar
from apps.contas.models import Sessao
from apps.contas.navegador import descrever
from apps.nucleo.dono import obter_do_usuario

FORMULARIO = require_http_methods(["GET", "HEAD", "POST"])


def _ip(request) -> str:
    return request.META.get("REMOTE_ADDR", "")


def _iniciar_sessao(request, usuario) -> None:
    login(request, usuario)
    request.session["navegador"] = descrever(request.headers.get("User-Agent", ""))


def _tentar_cadastro(request, form) -> int:
    """Limita as tentativas de adivinhar o código. Errar outro campo não conta."""
    conta = f"cadastro:{_ip(request)}"
    try:
        reservar(conta, _ip(request))
    except TentativasEmExcesso as erro:
        messages.error(request, aviso_de_espera(erro))
        return 429
    form.full_clean()
    if not {"convite", "codigo_instalacao"} & form.errors.keys():
        liberar(conta, _ip(request))
    return 200


@login_not_required
@FORMULARIO
def cadastrar(request):
    if request.user.is_authenticated:
        return redirect("nucleo:inicio")
    primeiro = servicos.cadastro_aberto()
    form = CadastroForm(request.POST or None, primeiro=primeiro)
    status = 200
    if request.method == "POST":
        status = _tentar_cadastro(request, form)
    if status == 200 and form.is_valid():
        dados = form.cleaned_data
        try:
            usuario, codigos = servicos.cadastrar(
                dados["email"],
                dados["nome"],
                dados["senha"],
                _ip(request),
                dados.get("convite", ""),
            )
        except servicos.CadastroFechado:  # outra pessoa chegou antes
            return redirect("contas:cadastrar")
        except servicos.EmailEmUso:
            form.add_error("email", "Já existe uma conta com este e-mail.")
        else:
            _iniciar_sessao(request, usuario)
            return render(request, "contas/codigos.html", {"codigos": codigos, "primeiro": True})
    contexto = {"form": form, "primeiro": primeiro}
    return render(request, "contas/cadastrar.html", contexto, status=status)


@login_not_required
@FORMULARIO
def entrar(request):
    if request.user.is_authenticated:
        return redirect("nucleo:inicio")
    if servicos.cadastro_aberto():
        return redirect("contas:cadastrar")
    destino = request.POST.get("next") or request.GET.get("next", "")
    form = EntrarForm(request.POST or None)
    status = 200
    if form.is_valid():
        dados = form.cleaned_data
        try:
            usuario = servicos.verificar_acesso(
                request, dados["email"], dados["senha"], _ip(request)
            )
        except TentativasEmExcesso as erro:
            form.add_error(None, aviso_de_espera(erro))
            status = 429
        except servicos.CredenciaisInvalidas:
            form.add_error(None, "E-mail ou senha incorretos.")
        else:
            _iniciar_sessao(request, usuario)
            seguro = url_has_allowed_host_and_scheme(
                destino, {request.get_host()}, require_https=request.is_secure()
            )
            return redirect(destino if seguro else "nucleo:inicio")
    contexto = {"form": form, "destino": destino}
    return render(request, "contas/entrar.html", contexto, status=status)


@login_not_required
@FORMULARIO
def recuperar(request):
    form = RecuperarForm(request.POST or None)
    status = 200
    if form.is_valid():
        dados = form.cleaned_data
        try:
            servicos.recuperar_senha(dados["email"], dados["codigo"], dados["senha"], _ip(request))
        except TentativasEmExcesso as erro:
            form.add_error(None, aviso_de_espera(erro))
            status = 429
        except servicos.CredenciaisInvalidas:
            form.add_error(None, "E-mail ou código incorretos, ou código já usado.")
        else:
            logout(request)  # o acesso deste navegador, se havia, acabou de ser encerrado
            messages.success(request, "Senha alterada. Entre com a nova senha.")
            return redirect("contas:entrar")
    return render(request, "contas/recuperar.html", {"form": form}, status=status)


@require_POST
def sair(request):
    registrar("acesso.saiu", usuario=request.user, ip=_ip(request))
    logout(request)
    return redirect("contas:entrar")


def _pagina_seguranca(request, *, trocar=None, codigos=None, status=200):
    contexto = {
        "acessos": servicos.acessos_ativos(request.user, request.session.session_key),
        "eventos": Evento.objects.filter(usuario=request.user)[:15],
        "form_senha": trocar or TrocarSenhaForm(usuario=request.user, prefix="trocar"),
        "form_codigos": codigos or SenhaAtualForm(usuario=request.user, prefix="codigos"),
    }
    return render(request, "contas/seguranca.html", contexto, status=status)


@require_safe
def seguranca(request):
    return _pagina_seguranca(request)


@require_POST
def trocar_senha(request):
    form = TrocarSenhaForm(request.POST, usuario=request.user, prefix="trocar")
    status = confirmar_senha(request, form)
    if status != 200:
        return _pagina_seguranca(request, trocar=form if status == 422 else None, status=status)
    servicos.trocar_senha(
        request.user, form.cleaned_data["senha"], request.session.session_key, _ip(request)
    )
    update_session_auth_hash(request, request.user)
    messages.success(request, "Senha alterada. Os outros acessos foram encerrados.")
    return redirect("contas:seguranca")


@require_POST
def gerar_codigos(request):
    form = SenhaAtualForm(request.POST, usuario=request.user, prefix="codigos")
    status = confirmar_senha(request, form)
    if status != 200:
        return _pagina_seguranca(request, codigos=form if status == 422 else None, status=status)
    codigos = servicos.gerar_codigos(request.user, _ip(request))
    return render(request, "contas/codigos.html", {"codigos": codigos})


@require_POST
def encerrar_acesso(request, pk: int):
    sessao = obter_do_usuario(Sessao, request.user, pk=pk)
    servicos.encerrar_acesso(request.user, sessao, _ip(request))
    messages.success(request, "Acesso encerrado.")
    return redirect("contas:seguranca")
