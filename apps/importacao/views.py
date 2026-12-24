from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from apps.caixa.servicos import OperacaoInvalida, configuracao
from apps.categorias.models import Categoria
from apps.importacao import previa as pagina_da_previa
from apps.importacao import servicos
from apps.importacao.forms import ColunasForm, EnviarForm
from apps.importacao.interpretar import sugerir
from apps.importacao.models import LoteImportacao
from apps.nucleo import acoes
from apps.nucleo.acoes import ip_de
from apps.nucleo.dono import obter_do_usuario

FORMULARIO = require_http_methods(["GET", "HEAD", "POST"])
Estado = LoteImportacao.Estado
AMOSTRA = 12


@FORMULARIO
def lista(request):
    if configuracao(request.user) is None:
        messages.info(request, "Informe antes o seu saldo inicial.")
        return redirect("caixa:configurar")
    enviado = (request.POST, request.FILES) if request.method == "POST" else ()
    form = EnviarForm(*enviado, usuario=request.user)
    if request.method == "POST" and form.is_valid():
        arquivo, cartao = form.cleaned_data["arquivo"], form.cleaned_data["cartao"]
        try:
            if arquivo.size > 5 * 1024 * 1024:
                raise OperacaoInvalida("O arquivo passa de 5 MB.")
            lote, pendente = servicos.receber(
                request.user, arquivo.name, arquivo.read(), cartao, ip_de(request)
            )
        except OperacaoInvalida as erro:
            form.add_error("arquivo", str(erro))
        else:
            if pendente:
                messages.info(request, "Este arquivo já estava em espera. Continue de onde parou.")
            return redirect("importacao:detalhe", lote.pk)
    lotes = LoteImportacao.objects.do_usuario(request.user).select_related("cartao")[:30]
    return render(request, "importacao/lista.html", {"form": form, "lotes": lotes})


@require_safe
def detalhe(request, pk: int):
    """Leva à etapa certa. Depois de importado, mostra o que foi criado."""
    lote = obter_do_usuario(LoteImportacao, request.user, pk=pk)
    if lote.estado != Estado.IMPORTADO:
        etapa = "colunas" if lote.estado == Estado.COLUNAS else "previa"
        return redirect(f"importacao:{etapa}", pk)
    linhas = lote.linhas.filter(registro__isnull=False)
    contexto = {"lote": lote, "pagina": Paginator(linhas, 50).get_page(request.GET.get("pagina"))}
    return render(request, "importacao/resultado.html", contexto)


def _pendente(request, pk: int) -> LoteImportacao | None:
    lote = obter_do_usuario(LoteImportacao, request.user, pk=pk)
    if lote.estado == Estado.IMPORTADO:
        messages.info(request, "Esta importação já foi concluída. Nada foi duplicado.")
        return None
    return lote


@FORMULARIO
def colunas(request, pk: int):
    lote = _pendente(request, pk)
    if lote is None:
        return redirect("importacao:detalhe", pk)
    linhas = list(lote.linhas.values_list("celulas", flat=True)[:230])
    mapa = lote.mapa or sugerir(linhas, cartao=bool(lote.cartao_id))
    topo = linhas[mapa["cabecalho"] - 1] if mapa["cabecalho"] else [""] * len(linhas[0])
    titulos = [f"Coluna {i}" + (f": {t[:40]}" if t else "") for i, t in enumerate(topo, 1)]
    form = ColunasForm(
        request.POST or None, initial=mapa, titulos=titulos, cartao=bool(lote.cartao_id)
    )
    if request.method == "POST" and form.is_valid():
        try:
            servicos.mapear(request.user, pk, form.cleaned_data["mapa"])
        except OperacaoInvalida as erro:
            form.add_error(None, str(erro))
        else:
            return redirect("importacao:previa", pk)
    contexto = {
        "lote": lote, "form": form, "falta_ano": mapa.get("falta_ano"),
        "titulos": range(1, len(linhas[0]) + 1), "amostra": enumerate(linhas[:AMOSTRA], 1),
        "refazendo": lote.estado == Estado.REVISAO,
    }  # fmt: skip
    return render(request, "importacao/colunas.html", contexto)


def _numeros(textos: list[str]) -> list[int]:
    return [int(t) for t in textos if t.isdecimal() and len(t) < 6][: pagina_da_previa.POR_PAGINA]


@FORMULARIO
def previa(request, pk: int):
    lote = _pendente(request, pk)
    if lote is None:
        return redirect("importacao:detalhe", pk)
    if lote.estado == Estado.COLUNAS:
        return redirect("importacao:colunas", pk)
    vista = request.GET.get("ver", "")
    vista = vista if vista in pagina_da_previa.VISTAS else ""
    linhas = servicos.do_corpo(lote).filter(pagina_da_previa.VISTAS[vista][1])
    pagina = Paginator(linhas, pagina_da_previa.POR_PAGINA).get_page(request.GET.get("pagina"))
    pares = None
    if request.method == "POST":
        numeros = _numeros(request.POST.getlist("numero"))
        try:
            _, pares = pagina_da_previa.salvar(request.user, pk, numeros, request.POST)
        except OperacaoInvalida as erro:
            messages.error(request, str(erro))
            return redirect("importacao:detalhe", pk)
        if not any(form.errors for _, form in pares):
            if request.POST.get("acao") == "conferir":
                return redirect("importacao:confirmar", pk)
            # Em uma vista filtrada, as linhas salvas saem dela: a página atual já é a próxima.
            passo = 1 if not vista and pagina.has_next() else 0
            messages.success(request, "Página salva. Nada foi lançado ainda.")
            destino = reverse("importacao:previa", args=[pk])
            return redirect(f"{destino}?ver={vista}&pagina={pagina.number + passo}")
        messages.error(request, "Corrija as linhas marcadas. As outras foram salvas.")
    config = configuracao(request.user)
    contexto = {
        "lote": lote, "pagina": pagina, "vista": vista, "vistas": pagina_da_previa.VISTAS,
        "pares": pares or pagina_da_previa.formularios(lote, list(pagina)),
        "resumo": pagina_da_previa.resumo(lote),
        "inicio": config.data_inicial if config and not lote.cartao_id else None,
        "categorias": Categoria.objects.do_usuario(request.user)
        .filter(arquivada=False).select_related("pai").order_by("natureza", "nome"),
    }  # fmt: skip
    return render(request, "importacao/previa.html", contexto)


@require_POST
def categoria(request, pk: int):
    if _pendente(request, pk) is None:
        return redirect("importacao:detalhe", pk)
    texto = request.POST.get("categoria", "")
    minhas = Categoria.objects.do_usuario(request.user).filter(arquivada=False)
    escolhida = minhas.filter(pk=texto).first() if texto.isdecimal() and len(texto) < 15 else None
    if escolhida is None:
        messages.error(request, "Escolha uma categoria.")
    else:
        try:
            quantas = servicos.preencher_categoria(request.user, pk, escolhida)
            messages.success(request, f"Categoria aplicada em {quantas} linhas que não tinham.")
        except OperacaoInvalida as erro:
            messages.error(request, str(erro))
    return redirect("importacao:previa", pk)


@FORMULARIO
def confirmar(request, pk: int):
    lote = _pendente(request, pk)
    if lote is None:
        return redirect("importacao:detalhe", pk)
    if lote.estado == Estado.COLUNAS:
        return redirect("importacao:colunas", pk)
    if request.method == "POST":
        try:
            suspeitas = servicos.confirmar(request.user, pk, ip_de(request))
        except OperacaoInvalida as erro:
            messages.error(request, str(erro))
            return redirect(reverse("importacao:previa", args=[pk]) + "?ver=erros")
        else:
            if not suspeitas:
                messages.success(request, "Importação concluída.")
                return redirect("importacao:detalhe", pk)
            messages.warning(
                request,
                f"Nada foi importado: {suspeitas} linhas parecem já lançadas depois da prévia. "
                "Elas foram desmarcadas. Confira e confirme de novo.",
            )
        return redirect("importacao:previa", pk)
    contexto = {"lote": lote, "resumo": pagina_da_previa.resumo(lote)}
    return render(request, "importacao/confirmar.html", contexto)


@FORMULARIO
def descartar(request, pk: int):
    if _pendente(request, pk) is None:
        return redirect("importacao:detalhe", pk)
    return acoes.confirmar(
        request,
        titulo="Descartar importação",
        texto="A área de espera deste arquivo será apagada. Nenhum lançamento seu muda.",
        botao="Descartar",
        voltar=reverse("importacao:detalhe", args=[pk]),
        destino=reverse("importacao:lista"),
        executar=lambda: servicos.descartar(request.user, pk, ip_de(request)),
        sucesso="Importação descartada.",
    )
