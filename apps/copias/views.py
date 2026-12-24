from datetime import datetime

from django.contrib import messages
from django.http import FileResponse, Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST, require_safe

from apps.auditoria.servicos import registrar
from apps.contas.confirmacao import confirmar_senha
from apps.contas.forms import SenhaAtualForm
from apps.copias import executar, pastas
from apps.copias.situacao import chave_na_tela, responsavel, situacao
from apps.nucleo.acoes import ip_de
from config.ambiente import AMBIENTE


def _exigir_responsavel(request) -> None:
    if not responsavel(request.user):
        raise Http404


def _pagina(request, form=None, status=200):
    contexto = situacao() | {"form": form or SenhaAtualForm(usuario=request.user, prefix="chave")}
    return render(request, "copias/lista.html", contexto, status=status)


@require_safe
def lista(request):
    _exigir_responsavel(request)
    return _pagina(request)


@require_POST
def agora(request):
    _exigir_responsavel(request)
    feita, motivo = executar.rodar("agora")
    if feita:
        registrar("copia.feita", usuario=request.user, ip=ip_de(request))
        messages.success(request, "Cópia feita e conferida.")
    else:
        messages.error(request, motivo)
    return redirect("copias:lista")


@require_safe
def baixar(request, nome: str):
    _exigir_responsavel(request)
    copia = pastas.obter(AMBIENTE, nome)
    if copia is None:
        raise Http404
    registrar("copia.baixada", usuario=request.user, ip=ip_de(request))
    pastas.anotar(AMBIENTE, baixada={"quando": datetime.now().isoformat(timespec="seconds")})
    return FileResponse(copia.caminho.open("rb"), as_attachment=True, filename=copia.nome)


@require_POST
def chave(request):
    _exigir_responsavel(request)
    if not chave_na_tela():
        raise Http404
    form = SenhaAtualForm(request.POST, usuario=request.user, prefix="chave")
    status = confirmar_senha(request, form)
    if status != 200:
        return _pagina(request, form if status == 422 else None, status)
    registrar("copia.recuperacao_vista", usuario=request.user, ip=ip_de(request))
    valor = pastas.ler_segredos(AMBIENTE)["FIN_CHAVE_COPIAS"]
    pastas.anotar(AMBIENTE, chave_vista=True)
    return render(request, "copias/chave.html", {"valor": valor})
