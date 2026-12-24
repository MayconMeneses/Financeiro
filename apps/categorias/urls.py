from django.urls import path

from apps.categorias import views

app_name = "categorias"
urlpatterns = [
    path("", views.lista, name="lista"),
    path("<int:pk>/", views.editar, name="editar"),
]
