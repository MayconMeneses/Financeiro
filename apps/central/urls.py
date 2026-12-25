from django.urls import path

from apps.central import recebimento, views

app_name = "central"
urlpatterns = [
    path("", views.plano, name="plano"),
    path("pagar/", views.pagar, name="pagar"),
    path("conferir/", views.conferir, name="conferir"),
    path("cancelar/", views.cancelar, name="cancelar"),
    path("ativar/<str:codigo>/", views.ativar, name="ativar"),
    path("contas/", recebimento.cadastrar, name="cadastrar"),
    path("contas/excluir/", recebimento.excluir, name="excluir"),
    path("atualizar/", recebimento.atualizar, name="atualizar"),
]
