from django import forms
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from apps.auditoria.servicos import registrar
from apps.categorias.models import Categoria, Natureza
from apps.nucleo.acoes import ip_de
from apps.nucleo.dono import obter_do_usuario
from apps.nucleo.historico import mudancas, retrato

CAMPOS = ("nome", "natureza", "pai", "essencial", "arquivada")


class CategoriaForm(forms.ModelForm):
    class Meta:
        model = Categoria
        fields = CAMPOS
        labels = {
            "natureza": "Usada em",
            "pai": "Dentro de",
            "essencial": "É uma despesa essencial",
            "arquivada": "Arquivar (some das listas, mantém o histórico)",
        }

    def __init__(self, *args, usuario, **kwargs):
        super().__init__(*args, **kwargs)
        minhas = Categoria.objects.do_usuario(usuario).filter(pai=None)
        # A categoria-mãe atual continua na lista mesmo arquivada, para salvar não soltar a filha.
        principais = minhas.filter(arquivada=False) | minhas.filter(pk=self.instance.pai_id)
        self.fields["pai"].queryset = principais.exclude(pk=self.instance.pk)
        self.fields["pai"].empty_label = "Nenhuma (categoria principal)"
        if self.instance.pk:
            del self.fields["natureza"]
        else:
            del self.fields["arquivada"]
            self.initial["natureza"] = Natureza.DESPESA

    def clean(self):
        dados = super().clean()
        pai = dados.get("pai")
        natureza = dados.get("natureza") or self.instance.natureza
        if pai and natureza and pai.natureza != natureza:
            self.add_error("pai", "Escolha uma categoria do mesmo tipo.")
        elif pai and self.instance.pk and self.instance.filhas.exists():
            self.add_error("pai", "Esta categoria já tem subcategorias.")
        return dados


@require_http_methods(["GET", "HEAD", "POST"])
def lista(request):
    form = CategoriaForm(request.POST or None, usuario=request.user)
    if form.is_valid() and _gravar(request, form, "categoria.criada"):
        messages.success(request, "Categoria criada.")
        return redirect("categorias:lista")
    minhas = Categoria.objects.do_usuario(request.user).select_related("pai")
    grupos = [
        (rotulo, sorted((c for c in minhas if c.natureza == valor), key=lambda c: str(c).lower()))
        for valor, rotulo in (("despesa", "Despesas"), ("receita", "Receitas"))
    ]
    return render(request, "categorias/lista.html", {"form": form, "grupos": grupos})


@require_http_methods(["GET", "HEAD", "POST"])
def editar(request, pk: int):
    categoria = obter_do_usuario(Categoria, request.user, pk=pk)
    antes = retrato(categoria, CAMPOS)
    form = CategoriaForm(request.POST or None, instance=categoria, usuario=request.user)
    if form.is_valid() and _gravar(request, form, "categoria.alterada", antes):
        messages.success(request, "Categoria alterada.")
        return redirect("categorias:lista")
    return render(request, "categorias/editar.html", {"form": form, "categoria": categoria})


def _gravar(request, form, operacao: str, antes: dict | None = None) -> bool:
    form.instance.usuario = request.user
    if form.instance.natureza == Natureza.RECEITA:
        form.instance.essencial = False
    try:
        with transaction.atomic():
            categoria = form.save()
            agora = retrato(categoria, CAMPOS)
            diferencas = mudancas(antes, agora) if antes else {"depois": agora}
            if diferencas:
                registrar(
                    operacao,
                    usuario=request.user,
                    objeto=categoria,
                    ip=ip_de(request),
                    **diferencas,
                )
    except IntegrityError:
        form.add_error("nome", "Já existe uma categoria com este nome.")
        return False
    return True
