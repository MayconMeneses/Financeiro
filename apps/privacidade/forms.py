from django import forms

from apps.contas.forms import SenhaAtualForm

FRASE = "EXCLUIR"


class ExcluirContaForm(SenhaAtualForm):
    confirmacao = forms.CharField(
        label=f"Digite {FRASE} para confirmar",
        max_length=20,
        widget=forms.TextInput(attrs={"autocomplete": "off", "spellcheck": "false"}),
    )
    apagar_copias = forms.BooleanField(
        label="Apagar também as cópias de segurança deste computador",
        help_text="Sem isso, elas continuam guardadas e podem trazer a conta de volta.",
        required=False,
    )

    def __init__(self, *args, pode_apagar_copias: bool, **kwargs):
        super().__init__(*args, **kwargs)
        if not pode_apagar_copias:  # as cópias têm o banco inteiro, não só esta conta
            del self.fields["apagar_copias"]

    def clean_confirmacao(self):
        if self.cleaned_data["confirmacao"].strip().upper() != FRASE:
            raise forms.ValidationError(f"Digite {FRASE}.")
        return FRASE
