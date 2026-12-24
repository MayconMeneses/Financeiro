from django.urls import path

from apps.caixa import views

app_name = "caixa"
urlpatterns = [path("", views.configurar, name="configurar")]
