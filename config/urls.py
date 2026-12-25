from django.urls import include, path

urlpatterns = [
    path("", include("apps.nucleo.urls")),
    path("conta/", include("apps.contas.urls")),
    path("saldo/", include("apps.caixa.urls")),
    path("categorias/", include("apps.categorias.urls")),
    path("receitas/", include("apps.receitas.urls")),
    path("despesas/", include("apps.despesas.urls")),
    path("cartoes/", include("apps.cartoes.urls")),
    path("familia/", include("apps.familia.urls")),
    path("orcamento/", include("apps.orcamento.urls")),
    path("planejamento/", include("apps.planejamento.urls")),
    path("reservas/", include("apps.reservas.urls")),
    path("investimentos/", include("apps.investimentos.urls")),
    path("sobras/", include("apps.sobras.urls")),
    path("relatorios/", include("apps.relatorios.urls")),
    path("importar/", include("apps.importacao.urls")),
    path("alertas/", include("apps.alertas.urls")),
    path("recorrencias/", include("apps.recorrencias.urls")),
    path("comprovantes/", include("apps.comprovantes.urls")),
    path("copias/", include("apps.copias.urls")),
    path("conta/dados/", include("apps.privacidade.urls")),
    path("central/", include("apps.central.urls")),
    path("assinatura/", include("apps.assinaturas.urls")),
]
handler404 = "apps.nucleo.views.pagina_404"
handler500 = "apps.nucleo.views.pagina_500"
