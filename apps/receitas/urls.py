from django.urls import path

from apps.receitas import views

app_name = "receitas"
urlpatterns = [
    path("", views.lista, name="lista"),
    path("nova/", views.nova, name="nova"),
    path("<int:pk>/", views.detalhe, name="detalhe"),
    path("<int:pk>/editar/", views.editar, name="editar"),
    path("<int:pk>/receber/", views.receber, name="receber"),
    path("<int:pk>/cancelar/", views.cancelar, name="cancelar"),
    path("<int:pk>/excluir/", views.excluir, name="excluir"),
    path("recebimentos/<int:pk>/estornar/", views.estornar, name="estornar"),
]
