from django.urls import path

from apps.relatorios import views

app_name = "relatorios"
urlpatterns = [
    path("", views.lista, name="lista"),
    path("<slug:nome>/", views.mostrar, name="mostrar"),
    path("<slug:nome>/arquivo/<slug:formato>/", views.arquivo, name="arquivo"),
]
