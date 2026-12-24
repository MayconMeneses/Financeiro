from django.urls import path

from apps.orcamento import views

app_name = "orcamento"
urlpatterns = [
    path("", views.mostrar, name="quadro"),
    path("<int:pk>/", views.definir, name="definir"),
    path("<int:pk>/remanejar/", views.remanejar, name="remanejar"),
]
