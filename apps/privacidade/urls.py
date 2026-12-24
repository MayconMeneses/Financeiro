from django.urls import path

from apps.privacidade import views

app_name = "dados"
urlpatterns = [
    path("", views.dados, name="dados"),
    path("baixar/", views.baixar, name="baixar"),
    path("excluir/", views.excluir, name="excluir"),
]
