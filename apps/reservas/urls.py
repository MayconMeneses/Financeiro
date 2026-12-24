from django.urls import path

from apps.reservas import views

app_name = "reservas"
urlpatterns = [
    path("", views.painel, name="painel"),
    path("reserva/", views.reserva, name="reserva"),
    path("distribuir/", views.distribuir, name="distribuir"),
    path("objetivos/novo/", views.objetivo_novo, name="objetivo_novo"),
    path("<int:pk>/", views.detalhe, name="detalhe"),
    path("<int:pk>/editar/", views.editar, name="editar"),
    path("<int:pk>/guardar/", views.guardar, name="guardar"),
    path("<int:pk>/retirar/", views.retirar, name="retirar"),
    path("<int:pk>/arquivar/", views.arquivar, name="arquivar"),
]
