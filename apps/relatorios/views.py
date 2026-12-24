from datetime import date

from django.contrib import messages
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import content_disposition_header
from django.views.decorators.http import require_safe

from apps.auditoria.servicos import registrar
from apps.cartoes.servicos.faturas import preparar
from apps.nucleo.acoes import ip_de
from apps.nucleo.tempo import hoje
from apps.recorrencias.servicos import gerar_pendentes
from apps.relatorios.base import Relatorio, Tabela, Tipo
from apps.relatorios.catalogo import RELATORIOS
from apps.relatorios.exportar import csv, excel, pdf
from apps.relatorios.filtros import FiltroForm, ler
from apps.relatorios.graficos import grafico_do
from apps.reservas.views import sem_saldo

FORMATOS = {"csv": (csv, "csv"), "excel": (excel, "xlsx"), "pdf": (pdf, "pdf")}
LINHAS_NA_TELA = 300


def _montar(request, nome: str) -> tuple[Relatorio, FiltroForm, Tabela | None]:
    """Prepara os dados como as outras telas: o valor não depende de qual foi aberta antes."""
    relatorio = RELATORIOS.get(nome)
    if relatorio is None:
        raise Http404
    form = ler(request.GET, request.user, relatorio)
    if not form.is_valid():
        return relatorio, form, None
    gerar_pendentes(request.user)
    preparar(request.user)
    return relatorio, form, relatorio.montar(request.user, form.cleaned_data)


@require_safe
def lista(request):
    return render(request, "relatorios/lista.html", {"relatorios": RELATORIOS.values()})


@require_safe
def mostrar(request, nome: str):
    if desvio := sem_saldo(request):
        return desvio
    relatorio, form, tabela = _montar(request, nome)
    contexto: dict = {"relatorio": relatorio, "form": form}
    if tabela:
        contexto |= {
            "colunas": tabela.colunas,
            "linhas": [_na_tela(tabela, i) for i in tabela.linhas[:LINHAS_NA_TELA]],
            "totais": [_na_tela(tabela, i) for i in tabela.totais],
            "cortadas": max(0, len(tabela.linhas) - LINHAS_NA_TELA),
            "notas": tabela.notas,
            "grafico": grafico_do(nome, tabela),
            "consulta": request.GET.urlencode(),
        }
    return render(request, "relatorios/mostrar.html", contexto)


def _na_tela(tabela: Tabela, linha) -> dict:
    celulas = [
        {
            "titulo": c.titulo,
            "texto": c.escrever(v),
            "numerica": c.numerica,
            "negativo": c.numerica and isinstance(v, int) and v < 0,
        }
        for c, v in zip(tabela.colunas, linha.valores, strict=True)
    ]
    url = reverse(linha.alvo[0], args=[linha.alvo[1]]) if linha.alvo else ""
    # O link fica no nome do lançamento: a descrição ou a primeira coluna de texto.
    textos = [n for n, c in enumerate(tabela.colunas) if c.tipo == Tipo.TEXTO]
    nomes = [n for n in textos if tabela.colunas[n].titulo == "Descrição"]
    no_link = (nomes or textos or [0])[0]
    return {"celulas": celulas, "alerta": linha.alerta, "url": url, "no_link": no_link}


@require_safe
def arquivo(request, nome: str, formato: str):
    if formato not in FORMATOS:
        raise Http404
    if desvio := sem_saldo(request):
        return desvio
    relatorio, form, tabela = _montar(request, nome)
    if tabela is None:
        messages.error(request, "Confira os filtros antes de baixar o arquivo.")
        consulta = request.GET.urlencode()
        return redirect(f"{reverse('relatorios:mostrar', args=[nome])}?{consulta}")
    modulo, extensao = FORMATOS[formato]
    dados = modulo.gerar(relatorio.titulo, form.descricao, tabela)
    usados = {c: _texto(v) for c, v in form.cleaned_data.items() if v}
    registrar(
        "relatorio.exportado", usuario=request.user, ip=ip_de(request),
        depois={"relatorio": nome, "formato": formato, "linhas": len(tabela.linhas)} | usados,
    )  # fmt: skip
    resposta = HttpResponse(dados, content_type=modulo.TIPO)
    nome_do_arquivo = f"{nome}-{hoje():%Y-%m-%d}.{extensao}"
    resposta["Content-Disposition"] = content_disposition_header(True, nome_do_arquivo)
    return resposta


def _texto(valor) -> str | int:
    if isinstance(valor, date):
        return f"{valor:%Y-%m}"
    return valor if isinstance(valor, str) else valor.pk
