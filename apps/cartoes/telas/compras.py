from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_safe

from apps.caixa.servicos import OperacaoInvalida, OperacaoRepetida
from apps.cartoes.consultas import extratos, parcelamentos
from apps.cartoes.forms import CompraForm, EstornoForm, ParcelamentoForm
from apps.cartoes.models import Cartao, Compra
from apps.cartoes.servicos import antecipacao as antecipacoes
from apps.cartoes.servicos import compras as servicos
from apps.familia.consultas import partes_da_conta
from apps.nucleo.acoes import confirmar, ip_de
from apps.nucleo.dono import obter_do_usuario
from apps.nucleo.tempo import hoje

FORMULARIO = require_http_methods(["GET", "HEAD", "POST"])
REPETIDA = "Este formulário já tinha sido gravado. Nada foi duplicado."
MAXIMO = 200


@require_safe
def lista(request):
    texto = request.GET.get("q", "").strip().replace("\x00", "")[:80]
    cartao = request.GET.get("cartao", "")
    compras = Compra.objects.do_usuario(request.user).select_related("cartao", "categoria__pai")
    if texto:
        compras = compras.filter(descricao__icontains=texto) | compras.filter(
            estabelecimento__icontains=texto
        )
    if cartao.isdecimal() and len(cartao) < 15:
        compras = compras.filter(cartao=cartao)
    itens = list(compras[: MAXIMO + 1])
    contexto = {
        "itens": itens[:MAXIMO],
        "cortado": len(itens) > MAXIMO,
        "q": texto,
        "cartao": cartao,
        "cartoes": Cartao.objects.do_usuario(request.user),
    }
    return render(request, "cartoes/compras.html", contexto)


@require_safe
def parcelados(request):
    todos = extratos(request.user)
    itens = [p for p in parcelamentos(request.user, todos, parcelas_total__gt=1) if p.pendentes]
    mensal: dict = {}
    for p in itens:
        for parcela in p.pendentes:
            mes = max(hoje(), parcela.fatura.vencimento).replace(day=1)
            mensal[mes] = mensal.get(mes, 0) + parcela.valor
    contexto = {
        "itens": itens,
        "total": sum(p.pendente for p in itens),
        "pago": sum(p.pago for p in itens),
        "meses": sorted(mensal.items())[:12],
        "tem_cartao": Cartao.objects.do_usuario(request.user).exists(),
    }
    return render(request, "cartoes/parcelamentos.html", contexto)


def dados_da_compra(form, existente: bool) -> dict:
    limpos = form.cleaned_data
    dados = {c: limpos.get(c) for c in servicos.CAMPOS} | {"existente": existente}
    for campo in ("custo_informado", "condicoes"):
        dados[campo] = dados[campo] or ""
    dados["pagas_antes"] = dados["pagas_antes"] or 0
    return dados


def _avisar_diferenca(request, compra: Compra, valor_parcela: int | None) -> None:
    if valor_parcela and valor_parcela * compra.parcelas_total != compra.valor_total:
        messages.warning(
            request,
            "Parcelas vezes o valor não dá o total original. Pode ser juro ou arredondamento. "
            "Mantivemos o que você informou.",
        )


def _primeira_fatura(form, compra: Compra | None):
    """Mudou a data ou o cartão sem mexer na fatura: ela volta a seguir a data."""
    mudou = {"data", "cartao"} & set(form.changed_data)
    if not compra or not mudou or "primeira" in form.changed_data:
        return form.cleaned_data.get("competencia")
    if servicos.na_fatura_automatica(compra):
        return None
    return form.cleaned_data.get("competencia")


def _formulario(request, classe, compra: Compra | None, inicial: dict, titulo: str):
    existente = classe is ParcelamentoForm
    form = classe(request.POST or None, usuario=request.user, initial=inicial)
    so_textos = compra is not None and servicos.tem_historico(compra)
    if so_textos:
        for nome in [n for n in form.fields if n not in (*servicos.TEXTOS, "chave")]:
            del form.fields[nome]
    if form.is_valid():
        valor_parcela = form.cleaned_data.get("valor_parcela")
        opcoes = {
            "primeira": _primeira_fatura(form, compra),
            "valor_parcela": valor_parcela,
            "ip": ip_de(request),
        }
        dados = dados_da_compra(form, existente)
        try:
            if compra is None:
                chave = form.cleaned_data["chave"]
                salva = servicos.criar(request.user, dados, chave=chave, **opcoes)
            else:
                if so_textos:
                    dados = {c: v for c, v in dados.items() if c in form.fields}
                salva = servicos.editar(request.user, compra.pk, dados, **opcoes)
        except OperacaoInvalida as erro:
            form.add_error("primeira" if "primeira" in form.fields else None, str(erro))
        except OperacaoRepetida:
            messages.info(request, REPETIDA)
            return redirect("cartoes:compras")
        else:
            messages.success(request, "Compra gravada. O saldo só muda quando a fatura for paga.")
            _avisar_diferenca(request, salva, valor_parcela)
            return redirect("cartoes:compra", salva.pk)
    contexto = {
        "form": form,
        "titulo": titulo,
        "sem_cartao": not Cartao.objects.do_usuario(request.user).exists(),
        "explicacao": "Já existe pagamento, crédito ou antecipação. Só os textos podem mudar."
        if so_textos
        else "",
        "voltar": reverse("cartoes:compra", args=[compra.pk])
        if compra
        else reverse("cartoes:parcelamentos" if existente else "cartoes:lista"),
    }
    return render(request, "nucleo/pagina_formulario.html", contexto)


@FORMULARIO
def nova(request):
    inicial = {"data": hoje()}
    cartoes = Cartao.objects.do_usuario(request.user).filter(arquivado=False)
    escolhido = request.GET.get("cartao", "")
    if escolhido.isdecimal() and len(escolhido) < 15:
        inicial["cartao"] = cartoes.filter(pk=escolhido).first()
    return _formulario(request, CompraForm, None, inicial, "Nova compra no cartão")


@FORMULARIO
def existente(request):
    return _formulario(request, ParcelamentoForm, None, {}, "Parcelamento existente")


@FORMULARIO
def editar(request, pk: int):
    compra = obter_do_usuario(Compra, request.user, pk=pk)
    if compra.cancelada_em:
        messages.info(request, "Uma compra cancelada não pode ser alterada.")
        return redirect("cartoes:compra", pk)
    primeira = compra.parcelas.select_related("fatura").first()
    inicial = {c: getattr(compra, c) for c in servicos.CAMPOS} | {
        "primeira": f"{primeira.fatura.vencimento:%Y-%m}",
        "valor_parcela": primeira.valor,
    }
    classe = ParcelamentoForm if compra.existente else CompraForm
    return _formulario(request, classe, compra, inicial, "Editar compra")


@require_safe
def compra(request, pk: int):
    registro = obter_do_usuario(Compra, request.user, pk=pk)
    todos = extratos(request.user, registro.cartao)
    situacoes = {e.fatura.pk: e for e in todos}
    resumo = next(iter(parcelamentos(request.user, todos, pk=pk)), None)
    parcelas = [(p, situacoes[p.fatura_id]) for p in registro.parcelas.select_related("fatura")]
    ativas = registro.antecipacoes.filter(desfeita_em=None)
    meus = request.user.comprovante_set
    editavel = not registro.cancelada_em
    contexto = {
        "item": registro,
        "resumo": resumo,
        "parcelas": parcelas,
        "creditos": registro.creditos.filter(removido_em=None),
        "antecipacoes": registro.antecipacoes.all(),
        "ativas": ativas,
        **partes_da_conta(registro),
        "comprovantes": meus.filter(compra=registro) | meus.filter(antecipacao__compra=registro),
        "pode_antecipar": editavel and bool(antecipacoes.antecipaveis(registro)),
        "pode_cancelar": editavel and not servicos.tem_historico(registro),
        "pode_estornar": editavel and servicos.estornavel(registro) > 0,
    }
    return render(request, "cartoes/compra.html", contexto)


@FORMULARIO
def cancelar(request, pk: int):
    registro = obter_do_usuario(Compra, request.user, pk=pk)
    voltar = reverse("cartoes:compra", args=[pk])
    return confirmar(
        request, titulo=f"Cancelar “{registro.descricao}”?",
        texto="As parcelas saem das faturas. A compra continua no histórico como cancelada.",
        botao="Cancelar compra", voltar=voltar, destino=voltar, sucesso="Compra cancelada.",
        executar=lambda: servicos.cancelar(request.user, pk, ip_de(request)),
    )  # fmt: skip


@FORMULARIO
def estornar(request, pk: int):
    registro = obter_do_usuario(Compra, request.user, pk=pk)
    inicial = {"valor": servicos.estornavel(registro)}
    form = EstornoForm(request.POST or None, usuario=request.user, initial=inicial)
    if form.is_valid():
        try:
            servicos.estornar(request.user, pk, ip=ip_de(request), **form.cleaned_data)
        except OperacaoInvalida as erro:
            form.add_error("valor", str(erro))
        except OperacaoRepetida:
            messages.info(request, REPETIDA)
            return redirect("cartoes:compra", pk)
        else:
            messages.success(request, "Estorno registrado como crédito na fatura atual.")
            return redirect("cartoes:compra", pk)
    contexto = {
        "form": form,
        "titulo": f"Estorno de “{registro.descricao}”",
        "explicacao": "O valor vira crédito na fatura atual. As parcelas continuam como estão, "
        "e o que passar da fatura abate as próximas.",
        "voltar": reverse("cartoes:compra", args=[pk]),
        "botao": "Registrar estorno",
    }
    return render(request, "nucleo/pagina_formulario.html", contexto)
