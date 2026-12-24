from django.urls import path

from apps.familia import views

app_name = "familia"
urlpatterns = [
    path("", views.painel, name="painel"),
    path("pessoas/nova/", views.pessoa_nova, name="pessoa_nova"),
    path("pessoas/<int:pk>/editar/", views.pessoa_editar, name="pessoa_editar"),
    path("paga-por-outra-pessoa/", views.paga_por, name="paga_por"),
    path("despesas/<int:pk>/dividir/", views.dividir_despesa, name="dividir_despesa"),
    path("compras/<int:pk>/dividir/", views.dividir_compra, name="dividir_compra"),
    path("divisoes/<int:pk>/", views.divisao, name="divisao"),
    path("divisoes/<int:pk>/receber/", views.receber, name="receber"),
    path("divisoes/<int:pk>/remover/", views.remover, name="remover"),
    path("reembolsos/<int:pk>/estornar/", views.estornar, name="reembolso_estornar"),
]
