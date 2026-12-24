from django.urls import path

from apps.copias import views

app_name = "copias"
urlpatterns = [
    path("", views.lista, name="lista"),
    path("agora/", views.agora, name="agora"),
    path("chave/", views.chave, name="chave"),
    path("baixar/<str:nome>/", views.baixar, name="baixar"),
]
