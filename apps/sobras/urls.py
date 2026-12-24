from django.urls import path

from apps.sobras import views

app_name = "sobras"
urlpatterns = [
    path("", views.lista, name="lista"),
    path("<int:pk>/destinar/", views.destinar, name="destinar"),
    path("destinos/<int:pk>/desfazer/", views.desfazer, name="desfazer"),
    path("destinos/<int:pk>/devolver/", views.devolver, name="devolver"),
    path("destinos/<int:pk>/manter/", views.manter, name="manter"),
]
