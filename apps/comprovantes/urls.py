from django.urls import path

from apps.comprovantes import views

app_name = "comprovantes"
urlpatterns = [
    path("enviar/", views.enviar, name="enviar"),
    path("<int:pk>/", views.abrir, name="abrir"),
    path("<int:pk>/remover/", views.remover, name="remover"),
]
