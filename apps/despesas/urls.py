from django.urls import path

from apps.despesas import views

app_name = "despesas"
urlpatterns = [
    path("", views.lista, name="lista"),
    path("nova/", views.nova, name="nova"),
    path("sugestao/", views.sugestao, name="sugestao"),
    path("<int:pk>/", views.detalhe, name="detalhe"),
    path("<int:pk>/editar/", views.editar, name="editar"),
    path("<int:pk>/pagar/", views.pagar, name="pagar"),
    path("<int:pk>/cancelar/", views.cancelar, name="cancelar"),
    path("<int:pk>/excluir/", views.excluir, name="excluir"),
    path("pagamentos/<int:pk>/estornar/", views.estornar, name="estornar"),
]
