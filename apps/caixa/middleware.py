from django.shortcuts import redirect

from apps.caixa.servicos import configuracao

# Funcionam mesmo antes de o saldo inicial ser informado.
LIVRES = {"contas", "caixa", "copias", "dados", "assinaturas", "central"}


class PrimeiroAcesso:
    """Pede o saldo inicial antes de abrir as telas financeiras."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view, args, kwargs):
        if not getattr(view, "login_required", True) or not request.user.is_authenticated:
            return None
        if request.resolver_match.namespace in LIVRES or configuracao(request.user):
            return None
        return redirect("caixa:configurar")
