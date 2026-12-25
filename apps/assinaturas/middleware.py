from django.shortcuts import redirect

from apps.assinaturas import prazos

# Com o prazo encerrado, a pessoa ainda paga, sai, troca a senha, leva os dados e exclui a conta.
LIVRES = {"assinaturas", "contas", "dados"}


class AssinaturaEmDia:
    """Sem pagamento, bloqueia só o uso. Nada é apagado e o acesso à conta continua."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view, args, kwargs):
        if not getattr(view, "login_required", True) or not request.user.is_authenticated:
            return None
        if not prazos.cobra(request.user):
            return None
        request.prazo = prazos.prazo(prazos.obter(request.user))
        if request.prazo.liberado or request.resolver_match.namespace in LIVRES:
            return None
        return redirect("assinaturas:painel")
