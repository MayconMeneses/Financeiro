import logging

import pytest
from django.test import Client

from apps.contas.models import Usuario
from tests.conftest import SENHA, criar_usuario, entrar

pytestmark = pytest.mark.django_db


def test_cabecalhos_nas_paginas(cliente_ana):
    r = cliente_ana.get("/")
    csp = r["Content-Security-Policy"]
    assert "default-src 'none'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "unsafe" not in csp
    assert "no-store" in r["Cache-Control"]
    assert r["X-Content-Type-Options"] == "nosniff"
    assert r["X-Frame-Options"] == "DENY"
    assert r["Referrer-Policy"] == "same-origin"
    assert "noindex" in r["X-Robots-Tag"]


def test_csrf_recusa_envio_sem_token(ana):
    cliente = Client(enforce_csrf_checks=True)
    r = entrar(cliente=cliente)[1]
    assert r.status_code == 403
    assert "Nada foi gravado" in r.content.decode()


def test_nome_com_html_e_exibido_como_texto(db):
    criar_usuario("Ana")
    Usuario.objects.update(nome="<script>alert(1)</script>")
    pagina = entrar()[0].get("/").content.decode()
    assert "<script>alert" not in pagina
    assert "&lt;script&gt;alert" in pagina


@pytest.mark.parametrize("texto", ["' OR 1=1 --", "x'; DROP TABLE usuario; --"])
def test_sql_na_entrada_e_so_texto(ana, texto):
    assert entrar(senha=texto)[1].status_code == 200
    dados = {"email": "ana@exemplo.test", "codigo": texto, "senha": SENHA, "senha_repetida": SENHA}
    assert Client().post("/conta/recuperar/", dados).status_code == 200
    assert Usuario.objects.count() == 1


def test_byte_nulo_nao_derruba(ana):
    assert entrar(senha="a\x00b")[1].status_code == 200


def test_404_com_caminho_de_volta():
    r = Client().get("/nao-existe/")
    assert r.status_code == 404
    assert 'href="/"' in r.content.decode()


def test_500_nao_mostra_detalhe_tecnico(cliente_ana, monkeypatch):
    def falhar(*a, **k):
        raise RuntimeError("segredo-interno")

    monkeypatch.setattr("apps.contas.views.servicos.acessos_ativos", falhar)
    cliente_ana.raise_request_exception = False
    r = cliente_ana.get("/conta/seguranca/")
    assert r.status_code == 500
    assert "segredo-interno" not in r.content.decode()
    assert r["X-Request-ID"] in r.content.decode()


def test_logs_nao_guardam_credenciais(ana, caplog):
    caplog.set_level(logging.DEBUG)
    cliente, _ = entrar()
    entrar(senha="senha-errada-visivel")
    assert SENHA not in caplog.text
    assert "senha-errada-visivel" not in caplog.text
    assert cliente.cookies["fin_sessao_teste"].value not in caplog.text


def test_paginas_publicas_e_robots():
    for url in ("/privacidade/", "/termos/", "/saude/"):
        assert Client().get(url).status_code == 200
    assert "Disallow: /" in Client().get("/robots.txt").content.decode()


def test_painel_central_ve_o_sistema_no_ar(monkeypatch):
    """Sem estes dois endereços exatos, o painel central avisa que o sistema caiu."""
    monkeypatch.setenv("FIN_VERSAO", "bd99e8ecd6575da79c67dfe18a23b5018ddeb5b9")
    assert Client().get("/readyz").status_code == 200
    assert Client().get("/version").json() == {"commit": "bd99e8ecd657"}
