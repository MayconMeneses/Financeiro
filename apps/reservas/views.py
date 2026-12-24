from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from apps.caixa.servicos import OperacaoInvalida, OperacaoRepetida, configuracao
from apps.dominio.dinheiro import escrever_reais
from apps.dominio.reservas import ETAPAS
from apps.nucleo.acoes import confirmar, ip_de
from apps.nucleo.dono import obter_do_usuario
from apps.planejamento.servicos import atualizar
from apps.recorrencias.servicos import gerar_pendentes
from apps.reservas import consultas, servicos
from apps.reservas.forms import GuardarForm, ObjetivoForm, ReservaForm, RetirarForm
from apps.reservas.models import Cofre

FORMULARIO = require_http_methods(["GET", "HEAD", "POST"])
PAGINA = "nucleo/pagina_formulario.html"


def sem_saldo(request):
    if configuracao(request.user) is None:
        messages.info(request, "Informe antes o seu saldo.")
        return redirect("caixa:configurar")
    return None


@require_safe
def painel(request):
    if resposta := sem_saldo(request):
        return resposta
    gerar_pendentes(request.user)
    resumo = atualizar(request.user)
    base = consultas.base_essencial(request.user)
    itens = consultas.guardados(request.user, base)
    fora = consultas.fora_do_saldo(request.user)
    disponivel = min(resumo["a_guardar"], resumo["livre"].total)
    partes = servicos.sugerir(request.user, disponivel)
    objetivos = [g for g in itens if g.cofre.tipo == Cofre.Tipo.OBJETIVO]
    contexto = resumo | {
        "reserva": next((g for g in itens if g.cofre.tipo == Cofre.Tipo.RESERVA), None),
        "objetivos": objetivos,
        "futuras": next((g for g in itens if g.cofre.tipo == Cofre.Tipo.DESPESAS), None),
        "arquivados": Cofre.objects.do_usuario(request.user).exclude(arquivado_em=None),
        "base": base,
        "fora": fora,
        "patrimonio": resumo["livre"].saldo + fora,
        "partes": partes,
        "visto": servicos.assinatura(partes),
        "total_sugerido": sum(valor for _, valor in partes),
        "pedem": sum(g.falta_no_mes for g in objetivos),
    }
    contexto["passa_do_plano"] = max(0, contexto["pedem"] - max(0, disponivel))
    return render(request, "reservas/painel.html", contexto)


@require_safe
def detalhe(request, pk: int):
    cofre = obter_do_usuario(Cofre, request.user, pk=pk)
    base = consultas.base_essencial(request.user)
    guardado = next(
        (g for g in consultas.guardados(request.user, base) if g.cofre.pk == pk), None
    ) or consultas.Guardado(cofre, meta=cofre.meta)
    etapas = []
    if cofre.tipo == Cofre.Tipo.RESERVA and base.mensal:
        etapas = [(n, base.mensal * n, max(0, base.mensal * n - guardado.total)) for n in ETAPAS]
    contexto = {
        "g": guardado,
        "cofre": cofre,
        "base": base,
        "etapas": etapas,
        "historico": cofre.alocacoes.all()[:50],
    }
    return render(request, "reservas/detalhe.html", contexto)


def _gravar(request, form, cofre: Cofre | None, tipo: str, fixos: dict, textos: dict):
    if form.is_valid():
        dados = {c: v for c, v in form.cleaned_data.items() if c != "chave"} | fixos
        try:
            gravado = servicos.salvar(
                request.user, cofre.pk if cofre else None, tipo, dados, ip_de(request)
            )
        except OperacaoInvalida as erro:
            form.add_error(None, str(erro))
        else:
            messages.success(request, "Gravado.")
            return redirect("reservas:detalhe", pk=gravado.pk)
    voltar = reverse("reservas:detalhe", args=[cofre.pk]) if cofre else reverse("reservas:painel")
    return render(request, PAGINA, {"form": form, "voltar": voltar} | textos)


def _iniciais(cofre: Cofre | None) -> dict:
    return {c: getattr(cofre, c) for c in servicos.CAMPOS} if cofre else {}


@FORMULARIO
def reserva(request):
    atual = Cofre.objects.do_usuario(request.user).filter(tipo=Cofre.Tipo.RESERVA).first()
    form = ReservaForm(request.POST or None, usuario=request.user, initial=_iniciais(atual))
    base = consultas.base_essencial(request.user)
    explicacao = (
        f"Um mês das suas despesas essenciais custa {escrever_reais(base.mensal)} ({base.origem})."
        if base.mensal
        else "Ainda não há despesas essenciais suficientes para calcular a meta. Informe um valor "
        "ou preencha o orçamento."
    )
    textos = {
        "titulo": "Reserva de emergência",
        "explicacao": f"{explicacao} Você escolhe o que é essencial em Categorias.",
    }
    fixos = {"nome": "Reserva de emergência"}
    return _gravar(request, form, atual, Cofre.Tipo.RESERVA, fixos, textos)


@FORMULARIO
def objetivo_novo(request):
    form = ObjetivoForm(request.POST or None, usuario=request.user)
    return _gravar(request, form, None, Cofre.Tipo.OBJETIVO, {}, {"titulo": "Novo objetivo"})


@FORMULARIO
def editar(request, pk: int):
    cofre = obter_do_usuario(Cofre, request.user, pk=pk)
    if cofre.tipo == Cofre.Tipo.RESERVA:
        return redirect("reservas:reserva")
    if cofre.tipo == Cofre.Tipo.DESPESAS or cofre.arquivado_em:
        messages.error(request, "Só um objetivo ativo pode ser editado.")
        return redirect("reservas:detalhe", pk=pk)
    form = ObjetivoForm(request.POST or None, usuario=request.user, initial=_iniciais(cofre))
    return _gravar(request, form, cofre, cofre.tipo, {}, {"titulo": f"Editar {cofre}"})


def _mover(request, pk: int, classe, acao, textos: dict, sucesso: str):
    cofre = obter_do_usuario(Cofre, request.user, pk=pk)
    if resposta := sem_saldo(request):
        return resposta
    form = classe(request.POST or None, usuario=request.user)
    if form.is_valid():
        try:
            acao(request.user, pk, ip=ip_de(request), **form.cleaned_data)
        except OperacaoRepetida:
            messages.info(request, "Esta operação já tinha sido registrada. Nada foi duplicado.")
            return redirect("reservas:detalhe", pk=pk)
        except OperacaoInvalida as erro:
            form.add_error("valor", str(erro))
        else:
            messages.success(request, sucesso)
            return redirect("reservas:detalhe", pk=pk)
    contexto = {"form": form, "voltar": reverse("reservas:detalhe", args=[pk])}
    contexto["titulo"] = f"{textos['botao']}: {cofre}"
    return render(request, PAGINA, contexto | textos)


@FORMULARIO
def guardar(request, pk: int):
    textos = {
        "botao": "Guardar",
        "explicacao": "O dinheiro continua no seu saldo, mas deixa de ser livre para gastar. "
        "Nada é movido no banco.",
    }
    return _mover(request, pk, GuardarForm, servicos.guardar, textos, "Valor guardado.")


@FORMULARIO
def retirar(request, pk: int):
    textos = {
        "botao": "Retirar",
        "explicacao": "O valor volta a ser livre. Vai comprar o que planejou? Retire antes e "
        "depois registre a compra, para ela não ser descontada duas vezes.",
    }
    sucesso = "Valor retirado. Ele voltou a ser livre."
    return _mover(request, pk, RetirarForm, servicos.retirar, textos, sucesso)


@FORMULARIO
def arquivar(request, pk: int):
    cofre = obter_do_usuario(Cofre, request.user, pk=pk)
    return confirmar(
        request, titulo=f"Arquivar “{cofre}”?",
        texto="O objetivo sai da lista e não recebe mais valores. O histórico continua guardado.",
        botao="Arquivar", voltar=reverse("reservas:detalhe", args=[pk]),
        destino=reverse("reservas:painel"), sucesso="Objetivo arquivado.",
        executar=lambda: servicos.arquivar(request.user, pk, ip_de(request)),
    )  # fmt: skip


@require_POST
def distribuir(request):
    if resposta := sem_saldo(request):
        return resposta
    try:
        total = servicos.aplicar_sugestao(
            request.user, visto=request.POST.get("visto", ""), ip=ip_de(request)
        )
    except OperacaoInvalida as erro:
        messages.error(request, str(erro))
    else:
        messages.success(request, f"{escrever_reais(total)} guardados como você aprovou.")
    return redirect("reservas:painel")
