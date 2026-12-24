from django.urls import path

from apps.contas import views, views_convites

app_name = "contas"
urlpatterns = [
    path("cadastrar/", views.cadastrar, name="cadastrar"),
    path("entrar/", views.entrar, name="entrar"),
    path("recuperar/", views.recuperar, name="recuperar"),
    path("sair/", views.sair, name="sair"),
    path("convites/", views_convites.convidar, name="convites"),
    path("convites/<int:pk>/cancelar/", views_convites.cancelar, name="cancelar_convite"),
    path(
        "contas/<int:pk>/bloquear/", views_convites.bloqueio, {"acao": "bloquear"}, name="bloquear"
    ),
    path(
        "contas/<int:pk>/reativar/", views_convites.bloqueio, {"acao": "reativar"}, name="reativar"
    ),
    path("seguranca/", views.seguranca, name="seguranca"),
    path("seguranca/senha/", views.trocar_senha, name="trocar_senha"),
    path("seguranca/codigos/", views.gerar_codigos, name="gerar_codigos"),
    path("seguranca/acessos/<int:pk>/encerrar/", views.encerrar_acesso, name="encerrar_acesso"),
]
