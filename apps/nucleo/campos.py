"""Campos e base dos formulários financeiros."""

from uuid import uuid4

from django import forms

from apps.categorias.models import Categoria
from apps.dominio.dinheiro import escrever_numero, ler_reais
from apps.nucleo.tempo import hoje


class CampoReais(forms.CharField):
    """Recebe '1.234,56' e entrega centavos inteiros."""

    def __init__(self, *, aceita_zero=False, aceita_negativo=False, **kwargs):
        self.aceita_zero, self.aceita_negativo = aceita_zero, aceita_negativo
        atributos = {"inputmode": "decimal", "autocomplete": "off", "placeholder": "0,00"}
        kwargs.setdefault("widget", forms.TextInput(attrs=atributos))
        super().__init__(max_length=20, **kwargs)

    def prepare_value(self, value):
        return escrever_numero(value) if isinstance(value, int) else value

    def clean(self, value):
        texto = super().clean(value)
        if not texto:
            return None
        negativo = self.aceita_negativo and texto.startswith("-")
        try:
            centavos = ler_reais(texto.removeprefix("-") if negativo else texto)
        except ValueError as erro:
            raise forms.ValidationError(str(erro)) from erro
        if centavos == 0 and not self.aceita_zero:
            raise forms.ValidationError("O valor precisa ser maior que zero.")
        return -centavos if negativo else centavos


class CampoData(forms.DateField):
    def __init__(self, *, ate_hoje=False, **kwargs):
        self.ate_hoje = ate_hoje
        widget = forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})
        super().__init__(widget=widget, input_formats=["%Y-%m-%d", "%d/%m/%Y"], **kwargs)

    def clean(self, value):
        data = super().clean(value)
        if data and not 2000 <= data.year <= 2100:
            raise forms.ValidationError("Confira o ano da data.")
        if data and self.ate_hoje and data > hoje():
            raise forms.ValidationError("A data não pode estar no futuro.")
        return data


class CampoDoUsuario(forms.ModelChoiceField):
    """Lista vazia até o formulário informar de quem são os registros."""

    def limitar(self, usuario, atual: int | None = None) -> None:
        raise NotImplementedError


class CampoCategoria(CampoDoUsuario):
    """Só oferece e só aceita categorias do próprio usuário."""

    def __init__(self, natureza: str, **kwargs):
        self.natureza = natureza
        super().__init__(Categoria.objects.none(), empty_label="Escolha", **kwargs)

    def limitar(self, usuario, atual: int | None = None) -> None:
        minhas = Categoria.objects.do_usuario(usuario).filter(natureza=self.natureza)
        permitidas = minhas.filter(arquivada=False) | minhas.filter(pk=atual)
        self.queryset = permitidas.select_related("pai").order_by("nome")


class FormFinanceiro(forms.Form):
    """Traz a chave que impede gravar duas vezes o mesmo envio."""

    opcionais: tuple[str, ...] = ()
    chave = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)

    def __init__(self, *args, usuario, **kwargs):
        super().__init__(*args, **kwargs)
        for nome, campo in self.fields.items():
            if isinstance(campo, CampoDoUsuario):
                atual = self.initial.get(nome)
                campo.limitar(usuario, getattr(atual, "pk", atual))

    def exigir_escolha(self, campo: str, restante: int) -> None:
        """Pagou ou recebeu menos: a pessoa precisa dizer o que acontece com o restante."""
        valor = self.cleaned_data.get("valor")
        if valor and valor < restante and not self.data.get(campo):
            self.add_error(campo, "Escolha uma das duas opções.")

    @property
    def extras_abertos(self) -> bool:
        return any(nome in self.errors for nome in self.opcionais) if self.is_bound else False
