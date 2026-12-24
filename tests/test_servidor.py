"""O sistema em um servidor: dentro de um caminho do domínio e atrás de um servidor web."""

import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path
from threading import Thread

import pytest
from django.conf import settings
from django.urls import reverse
from waitress.server import create_server

from scripts import servir

RAIZ = Path(__file__).resolve().parent.parent
PAGINAS = """
import json, django
django.setup()
from django.conf import settings as s
from django.test import Client
c = Client(headers={"host": "exemplo.test"})
def ver(caminho):
    r = c.get(caminho, secure=True)
    texto = "" if r.streaming else r.content.decode()
    return r.status_code, texto, dict(r.headers)
print(json.dumps({
    "cookies": [s.SESSION_COOKIE_NAME, s.SESSION_COOKIE_PATH, s.CSRF_COOKIE_NAME,
                s.CSRF_COOKIE_PATH],
    "manifesto": json.loads(ver("/manifesto.webmanifest")[1]),
    "servico": ver("/servico.js")[1], "ajuda": ver("/ajuda/"), "aviso": ver("/sistema-fechado/")[1],
    "estilo": ver("/estatico/estilo.css")[0], "privada": ver("/despesas/")[2]["Location"],
    "sem_https": c.get("/ajuda/")["Location"],
}))
"""


@pytest.fixture(scope="module")
def paginas():
    ambiente = {
        "FIN_AMBIENTE": "teste", "FIN_HTTPS": "1", "FIN_CODIGO_INSTALACAO": "codigo",
        "FIN_ENDERECOS": "exemplo.test", "FIN_PREFIXO": "/financas/", "PYTHONUTF8": "1",
        "DJANGO_SETTINGS_MODULE": "config.settings",
    }  # fmt: skip
    r = subprocess.run(  # noqa: S603
        [sys.executable, "-c", PAGINAS], cwd=RAIZ, env={**os.environ, **ambiente},
        capture_output=True, text=True, encoding="utf-8",
    )  # fmt: skip
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.splitlines()[-1])


def test_cookies_ficam_no_caminho_do_sistema(paginas):
    """O navegador recusa "__Host-" fora da raiz, e o acesso nunca funcionaria."""
    caminho = "/financas/"
    assert paginas["cookies"] == ["__Secure-sessao", caminho, "__Secure-csrf", caminho]


def test_aplicativo_nao_sai_do_seu_caminho(paginas):
    manifesto = paginas["manifesto"]
    assert {manifesto[c] for c in ("id", "scope", "start_url")} == {"/financas/"}
    assert all(i["src"].startswith("/financas/estatico/") for i in manifesto["icons"])
    assert 'AVISO = "/financas/sistema-fechado/"' in paginas["servico"]
    # O armazenamento do navegador é do domínio: só apaga o que é nosso.
    assert 'n.startsWith("financeiro-")' in paginas["servico"]


def test_paginas_e_arquivos_no_caminho(paginas):
    codigo, html, cabecalhos = paginas["ajuda"]
    assert codigo == paginas["estilo"] == 200
    assert 'href="/financas/estatico/estilo.css"' in html
    assert 'href="/' not in html.replace('href="/financas/', "")
    assert paginas["privada"].startswith("/financas/conta/entrar/")
    assert paginas["sem_https"] == "https://exemplo.test/financas/ajuda/"
    assert "Strict-Transport-Security" not in cabecalhos  # quem decide é o servidor web


def test_textos_falam_do_servidor(paginas):
    assert "iniciar.cmd" not in paginas["ajuda"][1] + paginas["aviso"]
    assert "Android" in paginas["ajuda"][1]


def test_sem_https_so_responde_neste_computador():
    assert servir.rede(8400, https=False, prefixo="") == {"listen": "127.0.0.1:8400 [::1]:8400"}


def test_visitante_e_identificado_atras_do_servidor_web():
    """Um endereço inventado pelo visitante não pode valer: conta só o último, do servidor web."""
    vistos = {}

    def aplicacao(environ, start_response):
        chaves = ("REMOTE_ADDR", "wsgi.url_scheme", "SCRIPT_NAME", "PATH_INFO")
        vistos.update({c: environ[c] for c in chaves})
        start_response("200 OK", [("Content-Type", "text/plain")])
        return [b"ok"]

    opcoes = servir.rede(0, https=True, prefixo="/financas") | {"listen": "127.0.0.1:0"}
    servidor = create_server(aplicacao, **opcoes)
    Thread(target=servidor.run, daemon=True).start()
    try:
        pedido = urllib.request.Request(
            f"http://127.0.0.1:{servidor.effective_port}/financas/despesas/",
            headers={"X-Forwarded-For": "6.6.6.6, 203.0.113.9", "X-Forwarded-Proto": "https"},
        )
        with urllib.request.urlopen(pedido, timeout=5) as r:  # noqa: S310
            assert r.status == 200
    finally:
        servidor.close()
    assert vistos == {
        "REMOTE_ADDR": "203.0.113.9", "wsgi.url_scheme": "https",
        "SCRIPT_NAME": "/financas", "PATH_INFO": "/despesas/",
    }  # fmt: skip


@pytest.mark.django_db
@pytest.mark.parametrize("nome", ["servico", "manifesto", "sem_conexao"])
def test_arquivos_do_aplicativo_nao_encerram_o_acesso(client, nome):
    """O navegador os busca sozinho, às vezes ainda com o cookie do acesso anterior."""
    client.cookies[settings.SESSION_COOKIE_NAME] = "acesso-antigo"
    assert not client.get(reverse(f"nucleo:{nome}")).cookies
