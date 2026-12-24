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
    path("robots.txt", views.robots, name="robots"),
]
