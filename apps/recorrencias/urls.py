from django.urls import path

from apps.recorrencias import views

app_name = "recorrencias"
urlpatterns = [
    path("", views.lista, name="lista"),
    path("nova/", views.nova, name="nova"),
    path("<int:pk>/valor/", views.valor, name="valor"),
    path("<int:pk>/encerrar/", views.encerrar, name="encerrar"),
]
