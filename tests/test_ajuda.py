"""Ajuda, instalação como aplicativo e página de sistema fechado."""

import re
from html import unescape
from pathlib import Path

import pytest
from django.conf import settings
from django.contrib.staticfiles import finders

from tests.conftest import entrar

pytestmark = pytest.mark.django_db
AJUDA = settings.BASE_DIR / "apps/nucleo/templates/nucleo/ajuda.html"
# Botões do navegador, fora do sistema.
DO_NAVEGADOR = {
    "Instalar",
    "Adicionar à tela inicial",
    "Adicionar à Tela de Início",
    "Instalar app",
}


def _textos_do_sistema() -> str:
    arquivos = [
        a
        for tipo in ("*.html", "*.py")
        for a in Path(settings.BASE_DIR, "apps").rglob(tipo)
        if a != AJUDA and "migrations" not in a.parts
    ]
    return unescape("\n".join(a.read_text(encoding="utf-8") for a in arquivos))


def test_todo_botao_citado_na_ajuda_existe():
    citados = set(re.findall("“([^”]+)”", AJUDA.read_text(encoding="utf-8"))) - DO_NAVEGADOR
    sistema = _textos_do_sistema()
    assert len(citados) > 20
    assert [c for c in sorted(citados) if c not in sistema] == []


def test_ajuda_abre_antes_de_entrar_e_no_primeiro_acesso(client, ana):
    assert client.get("/ajuda/").status_code == 200
    pagina = entrar()[0].get("/ajuda/").content.decode()
    assert "Seus dados</a>" in pagina  # com o menu
    assert "aria-current" not in pagina  # a Ajuda não é o Início
    ancoras = set(re.findall(r'href="#([^"]+)"', pagina))
    assert ancoras <= set(re.findall(r'id="([^"]+)"', pagina))


def test_manifesto_aponta_para_icones_que_existem(client):
    r = client.get("/manifesto.webmanifest")
    assert r.headers["Content-Type"] == "application/manifest+json"
    dados = r.json()
    assert (dados["start_url"], dados["display"]) == ("/", "standalone")
    for icone in dados["icons"]:
        arquivo = finders.find(icone["src"].removeprefix(f"/{settings.STATIC_URL.strip('/')}/"))
        inicio = Path(arquivo).read_bytes()[:24]
        lado = int.from_bytes(inicio[16:20])
        assert inicio[:4] == b"\x89PNG"
        assert icone["sizes"] == f"{lado}x{lado}"


def test_pagina_guardada_no_navegador_nao_tem_dados_da_conta(ana):
    pagina = entrar()[0].get("/sistema-fechado/").content.decode()
    assert "O sistema está fechado" in pagina
    assert ana.nome not in pagina
    assert "Sair" not in pagina


def test_servico_guarda_so_arquivos_visuais(client):
    r = client.get("/servico.js")
    assert r.headers["Content-Type"].startswith("text/javascript")
    lista = re.search(r"const ARQUIVOS = \[(.*?)\];", r.content.decode())[1]
    guardados = re.findall('"([^"]+)"', lista)
    assert len(guardados) == 7
    assert all(finders.find(g.removeprefix("/estatico/")) for g in guardados)
