from django.urls import path

from apps.importacao import views

app_name = "importacao"
urlpatterns = [
    path("", views.lista, name="lista"),
    path("<int:pk>/", views.detalhe, name="detalhe"),
    path("<int:pk>/colunas/", views.colunas, name="colunas"),
    path("<int:pk>/previa/", views.previa, name="previa"),
    path("<int:pk>/categoria/", views.categoria, name="categoria"),
    path("<int:pk>/confirmar/", views.confirmar, name="confirmar"),
    path("<int:pk>/descartar/", views.descartar, name="descartar"),
]
