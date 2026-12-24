from django.urls import path

from apps.cartoes.telas import antecipacao, compras, faturas

app_name = "cartoes"
urlpatterns = [
    path("", faturas.lista, name="lista"),
    path("iniciais/", faturas.iniciais, name="iniciais"),
    path("novo/", faturas.cartao_novo, name="cartao_novo"),
    path("<int:pk>/", faturas.cartao, name="cartao"),
    path("<int:pk>/editar/", faturas.cartao_editar, name="cartao_editar"),
    path("faturas/<int:pk>/", faturas.fatura, name="fatura"),
    path("faturas/<int:pk>/pagar/", faturas.pagar, name="fatura_pagar"),
    path("faturas/<int:pk>/incluir/", faturas.ajustar, name="fatura_ajustar"),
    path("pagamentos/<int:pk>/estornar/", faturas.estornar, name="pagamento_estornar"),
    path("lancamentos/<int:pk>/remover/", faturas.remover_ajuste, name="ajuste_remover"),
    path("compras/", compras.lista, name="compras"),
    path("compras/nova/", compras.nova, name="compra_nova"),
    path("compras/<int:pk>/", compras.compra, name="compra"),
    path("compras/<int:pk>/editar/", compras.editar, name="compra_editar"),
    path("compras/<int:pk>/cancelar/", compras.cancelar, name="compra_cancelar"),
    path("compras/<int:pk>/estornar/", compras.estornar, name="compra_estornar"),
    path("compras/<int:pk>/antecipar/", antecipacao.antecipar, name="compra_antecipar"),
    path("antecipacoes/<int:pk>/desfazer/", antecipacao.desfazer, name="antecipacao_desfazer"),
    path("parcelamentos/", compras.parcelados, name="parcelamentos"),
    path("parcelamentos/existente/", compras.existente, name="parcelamento_existente"),
]
