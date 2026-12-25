from django.urls import path

from apps.nucleo import aplicativo, views

app_name = "nucleo"
urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("privacidade/", views.privacidade, name="privacidade"),
    path("termos/", views.termos, name="termos"),
    path("ajuda/", views.ajuda, name="ajuda"),
    path("manifesto.webmanifest", aplicativo.manifesto, name="manifesto"),
    path("servico.js", aplicativo.servico, name="servico"),
    path("sistema-fechado/", aplicativo.sem_conexao, name="sem_conexao"),
    path("saude/", views.saude, name="saude"),
    # Endereços que o painel central consulta para saber se o sistema está no ar.
    path("readyz", views.saude, name="pronto"),
    path("version", views.versao, name="versao"),
    path("robots.txt", views.robots, name="robots"),
]
