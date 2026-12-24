from django.urls import path

from apps.alertas import views

app_name = "alertas"
urlpatterns = [
    path("", views.lista, name="lista"),
    path("configurar/", views.configurar, name="configurar"),
]
