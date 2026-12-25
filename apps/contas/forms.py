"""Formulários com campos explícitos: o que não está listado aqui nunca é gravado."""

from django import forms
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.utils.crypto import constant_time_compare

from apps.contas import convites
from apps.contas.models import Usuario

DICA_SENHA = "Pelo menos 12 caracteres. Uma frase longa é mais fácil de lembrar."


def campo_de_senha(rotulo: str, *, nova: bool, ajuda: str = "") -> forms.CharField:
    preenchimento = "new-password" if nova else "current-password"
    campo = forms.PasswordInput(attrs={"autocomplete": preenchimento, "maxlength": 128})
    return forms.CharField(label=rotulo, strip=False, widget=campo, max_length=128, help_text=ajuda)


def _email() -> forms.EmailField:
    return forms.EmailField(
        label="E-mail",
        max_length=254,
        widget=forms.EmailInput(attrs={"autocomplete": "username", "spellcheck": "false"}),
    )


class NovaSenhaMixin(forms.Form):
    """Confere a repetição e aplica a política de senha."""

    def clean(self):
        dados = super().clean() or {}
        senha, repetida = dados.get("senha"), dados.get("senha_repetida")
        if senha and repetida and senha != repetida:
            self.add_error("senha_repetida", "As duas senhas não são iguais.")
        elif senha:
            usuario = getattr(self, "usuario", None) or Usuario(
                email=dados.get("email", ""), nome=dados.get("nome", "")
            )
            try:
                validate_password(senha, usuario)
            except forms.ValidationError as erro:
                self.add_error("senha", erro)
        return dados


class CadastroForm(NovaSenhaMixin):
    nome = forms.CharField(
        label="Como quer ser chamado",
        max_length=80,
        widget=forms.TextInput(attrs={"autocomplete": "name"}),
    )
    email = _email()
    senha = campo_de_senha("Senha", nova=True, ajuda=DICA_SENHA)
    senha_repetida = campo_de_senha("Repita a senha", nova=True)

    def __init__(self, *args, primeiro: bool, **kwargs):
        super().__init__(*args, **kwargs)
        if not primeiro:
            self.fields["convite"] = forms.CharField(
                label="Código do convite",
                max_length=40,
                help_text="Quem administra o sistema envia este código.",
                widget=forms.TextInput(attrs={"autocomplete": "off", "spellcheck": "false"}),
            )
        elif settings.CODIGO_INSTALACAO:
            self.fields["codigo_instalacao"] = campo_de_senha("Código de instalação", nova=False)

    def clean_codigo_instalacao(self):
        codigo = self.cleaned_data["codigo_instalacao"]
        if not constant_time_compare(codigo, settings.CODIGO_INSTALACAO):
            raise forms.ValidationError("Código de instalação incorreto.")
        return codigo

    def clean_convite(self):
        codigo = self.cleaned_data["convite"]
        if not convites.valido(codigo):
            raise forms.ValidationError("Convite incorreto, vencido ou já usado.")
        return codigo


class ConviteForm(forms.Form):
    para = forms.CharField(
        label="Para quem é",
        max_length=80,
        help_text="Só para você reconhecer o convite na lista.",
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
    )


class EntrarForm(forms.Form):
    email = _email()
    senha = campo_de_senha("Senha", nova=False)


class RecuperarForm(NovaSenhaMixin):
    email = _email()
    codigo = forms.CharField(
        label="Código de recuperação",
        max_length=40,
        help_text="Um dos códigos mostrados quando a conta foi criada.",
        widget=forms.TextInput(attrs={"autocomplete": "off", "spellcheck": "false"}),
    )
    senha = campo_de_senha("Nova senha", nova=True, ajuda=DICA_SENHA)
    senha_repetida = campo_de_senha("Repita a nova senha", nova=True)


class PedirLinkForm(forms.Form):
    email = _email()


class NovaSenhaForm(NovaSenhaMixin):
    senha = campo_de_senha("Nova senha", nova=True, ajuda=DICA_SENHA)
    senha_repetida = campo_de_senha("Repita a nova senha", nova=True)

    def __init__(self, *args, usuario: Usuario, **kwargs):
        self.usuario = usuario
        super().__init__(*args, **kwargs)


class SenhaAtualForm(forms.Form):
    """Exige a senha atual em operações sensíveis."""

    senha_atual = campo_de_senha("Senha atual", nova=False)

    def __init__(self, *args, usuario: Usuario, **kwargs):
        self.usuario = usuario
        super().__init__(*args, **kwargs)

    def clean_senha_atual(self):
        senha = self.cleaned_data["senha_atual"]
        if not self.usuario.check_password(senha):
            raise forms.ValidationError("A senha atual não confere.")
        return senha


class TrocarSenhaForm(SenhaAtualForm, NovaSenhaMixin):
    senha = campo_de_senha("Nova senha", nova=True, ajuda=DICA_SENHA)
    senha_repetida = campo_de_senha("Repita a nova senha", nova=True)
    field_order = ("senha_atual", "senha", "senha_repetida")
