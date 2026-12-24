from django.urls import path

from apps.investimentos import views

app_name = "investimentos"
urlpatterns = [
    path("", views.lista, name="lista"),
    path("novo/", views.novo, name="novo"),
    path("<int:pk>/", views.detalhe, name="detalhe"),
    path("<int:pk>/editar/", views.editar, name="editar"),
    path("<int:pk>/aplicar/", views.aplicar, name="aplicar"),
    path("<int:pk>/resgatar/", views.resgatar, name="resgatar"),
    path("<int:pk>/rendimento/", views.render_, name="rendimento"),
    path("<int:pk>/saldo/", views.atualizar, name="atualizar"),
    path("<int:pk>/encerrar/", views.encerrar, name="encerrar"),
    path("registros/<int:pk>/estornar/", views.estornar, name="estornar"),
]
