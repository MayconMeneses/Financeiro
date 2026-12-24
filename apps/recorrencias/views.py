from datetime import timedelta

from django import forms
from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_safe

from apps.caixa.models import FormaPagamento
from apps.caixa.servicos import OperacaoInvalida, OperacaoRepetida
from apps.cartoes.models import Cartao
from apps.nucleo.acoes import confirmar, ip_de
from apps.nucleo.campos import CampoCategoria, CampoData, CampoReais, FormFinanceiro
from apps.nucleo.dono import obter_do_usuario
from apps.nucleo.tempo import hoje
from apps.recorrencias import servicos
from apps.recorrencias.models import Recorrencia, Responsabilidade, TipoDespesa

FORMULARIO = require_http_methods(["GET", "HEAD", "POST"])


class RecorrenciaForm(FormFinanceiro):
    opcionais = ("termina_em", "tipo", "responsabilidade")

    descricao = forms.CharField(label="Descrição", max_length=120)
    valor = CampoReais(label="Valor de cada conta")
    valor_estimado = forms.BooleanField(
        label="O valor muda a cada vez",
        required=False,
        help_text="Como água e energia. Você ajusta cada conta quando ela chegar.",
    )
    categoria = CampoCategoria("despesa", label="Categoria")
    forma = forms.ChoiceField(label="Forma de pagamento", choices=FormaPagamento.choices)
    frequencia = forms.ChoiceField(label="Repete", choices=Recorrencia.Frequencia.choices)
    intervalo_dias = forms.IntegerField(
        label="Quantos dias entre uma e outra",
        required=False,
        min_value=1,
        max_value=730,
        help_text="Só para “A cada tantos dias”.",
    )
    primeira = CampoData(label="Primeiro vencimento")
    termina_em = CampoData(label="Até quando", required=False, help_text="Vazio: sem data final.")
    tipo = forms.ChoiceField(label="Tipo", choices=TipoDespesa.choices, initial="fixa")
    responsabilidade = forms.ChoiceField(
        label="Responsabilidade", choices=Responsabilidade.choices, initial="pessoal"
    )

    def __init__(self, *args, usuario, **kwargs):
        super().__init__(*args, usuario=usuario, **kwargs)
        cartoes = Cartao.objects.do_usuario(usuario).filter(arquivado=False)
        self.cartoes = {f"cartao:{c.pk}": c for c in cartoes}
        no_cartao = [(valor, f"Cartão {c}") for valor, c in self.cartoes.items()]
        self.fields["forma"].choices = [*FormaPagamento.choices, *no_cartao]

    def clean(self):
        dados = super().clean()
        dados["cartao"] = self.cartoes.get(dados.get("forma", ""))
        if dados["cartao"]:
            dados["forma"] = ""
        primeira, fim = dados.get("primeira"), dados.get("termina_em")
        falta_intervalo = "intervalo_dias" not in self.errors and not dados.get("intervalo_dias")
        if dados.get("frequencia") == "personalizada" and falta_intervalo:
            self.add_error("intervalo_dias", "Informe o número de dias.")
        if primeira and primeira < hoje() - timedelta(days=31):
            self.add_error("primeira", "Use um vencimento dos últimos 31 dias ou futuro.")
        if primeira and fim and fim < primeira:
            self.add_error("termina_em", "A data final vem antes do primeiro vencimento.")
        return dados


class ValorForm(FormFinanceiro):
    valor = CampoReais(label="Novo valor")


@require_safe
def lista(request):
    todas = Recorrencia.objects.do_usuario(request.user).select_related("categoria__pai", "cartao")
    return render(
        request,
        "recorrencias/lista.html",
        {"ativas": todas.filter(encerrada_em=None), "encerradas": todas.exclude(encerrada_em=None)},
    )


@FORMULARIO
def nova(request):
    inicial = {"primeira": hoje(), "forma": "pix", "frequencia": "mensal"}
    form = RecorrenciaForm(request.POST or None, usuario=request.user, initial=inicial)
    if form.is_valid():
        dados = form.cleaned_data
        try:
            servicos.criar(request.user, dados, chave=dados["chave"], ip=ip_de(request))
        except OperacaoRepetida:
            messages.info(request, "Este formulário já tinha sido gravado. Nada foi duplicado.")
        else:
            texto = "As contas dos próximos 60 dias já estão nas despesas."
            if dados["cartao"]:
                texto = "A compra entra na fatura quando cada data chegar."
            messages.success(request, f"Recorrência criada. {texto}")
        return redirect("recorrencias:lista")
    contexto = {"form": form, "titulo": "Nova recorrência"}
    return render(request, "recorrencias/formulario.html", contexto)


@FORMULARIO
def valor(request, pk: int):
    recorrencia = obter_do_usuario(Recorrencia, request.user, pk=pk)
    form = ValorForm(
        request.POST or None, usuario=request.user, initial={"valor": recorrencia.valor}
    )
    if form.is_valid():
        try:
            n = servicos.alterar_valor(request.user, pk, form.cleaned_data["valor"], ip_de(request))
        except OperacaoInvalida as erro:
            messages.error(request, str(erro))
        else:
            messages.success(
                request, f"Valor alterado para as próximas. Contas já criadas e atualizadas: {n}."
            )
        return redirect("recorrencias:lista")
    contexto = {"form": form, "titulo": f"Novo valor de “{recorrencia.descricao}”", "ajuste": True}
    return render(request, "recorrencias/formulario.html", contexto)


@FORMULARIO
def encerrar(request, pk: int):
    recorrencia = obter_do_usuario(Recorrencia, request.user, pk=pk)
    lista_url = reverse("recorrencias:lista")
    return confirmar(
        request, titulo=f"Encerrar “{recorrencia.descricao}”?",
        texto="As contas futuras sem pagamento saem da lista. As pagas e as atrasadas permanecem.",
        botao="Encerrar recorrência", voltar=lista_url, destino=lista_url,
        sucesso="Recorrência encerrada.",
        executar=lambda: servicos.encerrar(request.user, pk, ip_de(request)),
    )  # fmt: skip
