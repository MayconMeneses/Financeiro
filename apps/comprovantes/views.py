from django.contrib import messages
from django.http import Http404, HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.http import content_disposition_header
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from apps.caixa.servicos import OperacaoInvalida
from apps.cartoes.models import Antecipacao, Compra, PagamentoFatura
from apps.comprovantes import servicos
from apps.comprovantes.models import Comprovante
from apps.despesas.models import Despesa, Pagamento
from apps.familia.models import Reembolso
from apps.nucleo.acoes import confirmar, ip_de
from apps.nucleo.dono import obter_do_usuario
from apps.receitas.models import Recebimento, Receita

ALVOS = {
    "despesa": Despesa, "pagamento": Pagamento, "receita": Receita, "recebimento": Recebimento,
    "compra": Compra, "pagamento_fatura": PagamentoFatura, "antecipacao": Antecipacao,
    "reembolso": Reembolso,
}  # fmt: skip


def _pagina(alvo: str, registro) -> str:
    match alvo:
        case "despesa" | "receita":
            return reverse(f"{alvo}s:detalhe", args=[registro.pk])
        case "compra":
            return reverse("cartoes:compra", args=[registro.pk])
        case "antecipacao":
            return reverse("cartoes:compra", args=[registro.compra_id])
        case "pagamento_fatura":
            return reverse("cartoes:fatura", args=[registro.fatura_id])
        case "reembolso":
            return reverse("familia:divisao", args=[registro.divisao_id])
        case "pagamento":
            return reverse("despesas:detalhe", args=[registro.despesa_id])
        case _:
            return reverse("receitas:detalhe", args=[registro.receita_id])


def _pagina_de(comprovante: Comprovante) -> str:
    alvo = next(a for a in ALVOS if getattr(comprovante, f"{a}_id"))
    return _pagina(alvo, getattr(comprovante, alvo))


@require_POST
def enviar(request):
    alvo, _, pk = request.POST.get("alvo", "").partition(":")
    if alvo not in ALVOS or not pk.isdecimal() or len(pk) > 15:
        raise Http404
    registro = obter_do_usuario(ALVOS[alvo], request.user, pk=int(pk))
    arquivo = request.FILES.get("arquivo")
    if arquivo is None:
        messages.error(request, "Escolha um arquivo PDF, JPG ou PNG de até 10 MB.")
        return redirect(_pagina(alvo, registro))
    try:
        _, repetido = servicos.anexar(
            request.user, alvo, registro, arquivo.name, arquivo.read(), ip_de(request)
        )
    except OperacaoInvalida as erro:
        messages.error(request, str(erro))
    else:
        messages.success(request, "Comprovante anexado.")
        if repetido:
            data = repetido.enviado_em.strftime("%d/%m/%Y")
            messages.warning(request, f"Atenção: o mesmo arquivo já foi enviado em {data}.")
    return redirect(_pagina(alvo, registro))


@require_safe
def abrir(request, pk: int):
    comprovante = obter_do_usuario(Comprovante, request.user, pk=pk)
    resposta = HttpResponse(servicos.abrir(comprovante), content_type=comprovante.tipo)
    # Imagem abre na tela; PDF é baixado, para não executar conteúdo dentro do sistema.
    baixar = not comprovante.tipo.startswith("image/")
    resposta["Content-Disposition"] = content_disposition_header(baixar, comprovante.nome) or ""
    return resposta


@require_http_methods(["GET", "HEAD", "POST"])
def remover(request, pk: int):
    comprovante = obter_do_usuario(Comprovante, request.user, pk=pk)
    pagina = _pagina_de(comprovante)
    return confirmar(
        request, titulo=f"Remover “{comprovante.nome}”?",
        texto="O arquivo será apagado e não poderá ser recuperado. O lançamento não muda.",
        botao="Remover comprovante", voltar=pagina, destino=pagina,
        sucesso="Comprovante removido.",
        executar=lambda: servicos.remover(comprovante, ip_de(request)),
    )  # fmt: skip
