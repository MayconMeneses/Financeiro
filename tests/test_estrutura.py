import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from django.core.management import call_command

RAIZ = Path(__file__).resolve().parent.parent
FONTES = [
    p
    for pasta in ("apps", "config", "scripts", "tests")
    for p in (RAIZ / pasta).rglob("*")
    if p.suffix in {".py", ".html", ".css", ".js"} and "__pycache__" not in p.parts
]


def test_nenhum_arquivo_passa_de_300_linhas():
    grandes = [p.name for p in FONTES if len(p.read_text("utf-8").splitlines()) > 300]
    assert not grandes


def test_paginas_sem_codigo_embutido():
    """A política CSP bloquearia estilo ou script dentro do HTML."""
    padrao = re.compile(r"<style|<script(?![^>]*src=)|\sstyle=|\son\w+=")
    ruins = [p.name for p in FONTES if p.suffix == ".html" and padrao.search(p.read_text("utf-8"))]
    assert not ruins


@pytest.mark.django_db
def test_migracoes_em_dia():
    call_command("makemigrations", "--check", "--dry-run", verbosity=0)


def _configuracao(codigo: str, **ambiente):
    base = {k: v for k, v in os.environ.items() if k == "FIN_DADOS" or not k.startswith("FIN_")}
    return subprocess.run(  # noqa: S603
        [sys.executable, "-c", codigo],
        cwd=RAIZ, env=base | ambiente | {"PYTHONUTF8": "1"},
        capture_output=True, text=True, encoding="utf-8",
    )  # fmt: skip


def test_https_exige_codigo_e_liga_as_protecoes():
    importar = "import config.settings as s;"
    r = _configuracao(importar, FIN_AMBIENTE="teste", FIN_HTTPS="1")
    assert "FIN_CODIGO_INSTALACAO" in r.stderr
    r = _configuracao(
        importar + "print(s.SESSION_COOKIE_SECURE, s.CSRF_COOKIE_SECURE, s.SECURE_SSL_REDIRECT,"
        "s.SECURE_HSTS_SECONDS > 0, s.SESSION_COOKIE_NAME, s.DEBUG, 'dono' in s.DATABASES)",
        FIN_AMBIENTE="real", FIN_HTTPS="1", FIN_CODIGO_INSTALACAO="x", FIN_DEPURAR="1",
    )  # fmt: skip
    assert r.stdout.split() == ["True"] * 4 + ["__Host-sessao", "False", "False"], r.stderr


def test_ambientes_nao_compartilham_cookie():
    codigo = "import config.settings as s; print(s.SESSION_COOKIE_NAME, s.CSRF_COOKIE_NAME)"
    nomes = [_configuracao(codigo, FIN_AMBIENTE=a).stdout.split() for a in ("real", "demo")]
    assert all(len(n) == 2 for n in nomes)
    assert not set(nomes[0]) & set(nomes[1])
