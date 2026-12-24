from django.urls import path

from apps.contas import views

app_name = "contas"
urlpatterns = [
    path("cadastrar/", views.cadastrar, name="cadastrar"),
    path("entrar/", views.entrar, name="entrar"),
    path("recuperar/", views.recuperar, name="recuperar"),
    path("sair/", views.sair, name="sair"),
    path("seguranca/", views.seguranca, name="seguranca"),
    path("seguranca/senha/", views.trocar_senha, name="trocar_senha"),
    path("seguranca/codigos/", views.gerar_codigos, name="gerar_codigos"),
    path("seguranca/acessos/<int:pk>/encerrar/", views.encerrar_acesso, name="encerrar_acesso"),
]
