from django.conf import settings
from django.shortcuts import redirect

from apps.central import servicos

# Com o plano bloqueado, a pessoa ainda paga, sai, troca a senha, leva os dados e exclui a conta.
LIVRES = {"central", "contas", "dados"}


class PlanoEmDia:
    """Bloqueia só o uso, e só quando o painel central disse que está bloqueado."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view, args, kwargs):
        if not settings.CENTRAL_LIGADA or not getattr(view, "login_required", True):
            return None
        if not request.user.is_authenticated or request.user.administrador:
            return None
        request.plano_central = servicos.situacao_de(request.user)
        if not request.plano_central or not request.plano_central.bloqueada:
            return None
        if request.resolver_match.namespace in LIVRES:
            return None
        return redirect("central:plano")
