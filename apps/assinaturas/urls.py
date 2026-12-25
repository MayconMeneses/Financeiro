from django.urls import path

from apps.assinaturas import aviso, views

app_name = "assinaturas"
urlpatterns = [
    path("", views.painel, name="painel"),
    path("mensal/", views.mensal, name="mensal"),
    path("anual/", views.anual, name="anual"),
    path("conferir/", views.conferir, name="conferir"),
    path("cancelar/", views.cancelar, name="cancelar"),
    path("aviso/", aviso.receber, name="aviso"),
]
