from django.urls import path

from apps.planejamento import views

app_name = "planejamento"
urlpatterns = [
    path("", views.recebimento, name="recebimento"),
    path("mes/", views.mes, name="mes"),
    path("guardar/", views.guardar, name="guardar"),
    path("guardar/ajustes/<int:pk>/desfazer/", views.desfazer, name="desfazer"),
    path("guardar/religar/", views.religar, name="religar"),
    path("guardar/recalcular/", views.recalcular, name="recalcular"),
]
