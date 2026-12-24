"""Varredura do sistema inteiro: nenhuma rota sem proteção e nenhum texto digitado vira código."""

import re
from html import unescape

import pytest
from django.apps import apps
from django.db import models
from django.test import Client

from apps.nucleo.management.commands.migrar import SOMENTE_INCLUSAO
from tests.conftest import SENHA, entrar
from tests.povoar import povoar, tabelas_com_dono
from tests.test_isolamento import PUBLICAS, rotas

pytestmark = pytest.mark.django_db
VENENO = "<script>x</script>\"'"


def test_todo_envio_sem_token_e_recusado(ana):
    cliente = Client(enforce_csrf_checks=True)
    cliente.force_login(ana)
    recusadas = 0
    for nome, url in rotas():
        if nome in PUBLICAS:
            continue
        status = cliente.post(url, {"senha_atual": SENHA}).status_code
        assert status in (403, 405), (nome, status)  # 405: rota só de leitura
        recusadas += status == 403
    assert recusadas >= 40


def _envenenar(usuario) -> int:
    """Troca todo texto livre da conta. Escolhas fixas e controles internos ficam como estão."""
    internos = {
        "resumo",
        "tipo",
        "estado",
        "formato",
        "chave_hash",
        "codigo_hash",
        "dados",
        "rota",
        "impressao",
    }
    trocados = 0
    for modelo in tabelas_com_dono():
        if modelo._meta.db_table in (*SOMENTE_INCLUSAO, "chave_operacao"):
            continue
        for campo in modelo._meta.concrete_fields:
            livre = isinstance(campo, models.CharField | models.TextField)
            # Campos curtos guardam códigos do sistema, nunca texto digitado.
            curto = campo.max_length and campo.max_length < 30
            if not livre or curto or campo.choices or campo.unique or campo.name in internos:
                continue
            # O número no fim respeita as regras de nome único de cada tabela.
            for registro in modelo._default_manager.filter(usuario=usuario):
                texto = f"{VENENO}{registro.pk}"[: campo.max_length]
                modelo._default_manager.filter(pk=registro.pk).update(**{campo.name: texto})
                trocados += 1
    apps.get_model("contas", "Usuario").objects.filter(pk=usuario.pk).update(nome=VENENO)
    return trocados


def test_percorre_todos_os_links_sem_erro_e_sem_codigo_injetado(cliente_ana, ana):
    """Segue cada link a partir do início, com texto malicioso em todos os campos livres."""
    povoar(ana, cliente_ana)
    assert _envenenar(ana) > 40
    entrar(cliente=cliente_ana)
    fila, vistos, paginas, com_veneno = ["/"], set(), 0, 0
    while fila:
        url = fila.pop()
        # Uma visita por página: filtros e meses diferentes mostram a mesma tela.
        forma = url.split("?")[0]
        if forma in vistos:
            continue
        vistos.add(forma)
        r = cliente_ana.get(url, follow=True)
        assert r.status_code == 200, url
        if not r["Content-Type"].startswith("text/html"):
            continue
        paginas += 1
        html = r.content.decode()
        assert "<script>x" not in html, url
        assert not re.search(r"<[^>]*\son\w+=", html), url
        com_veneno += "&lt;script&gt;x" in html
        for alvo in re.findall(r'href="([^"]*)"', html):
            alvo = unescape(alvo)
            if alvo.startswith("/") and not alvo.startswith(("//", "/estatico/")):
                fila.append(alvo)
            elif alvo.startswith("?"):
                fila.append(forma + alvo)
            else:
                assert alvo.startswith(("/estatico/", "#")), (url, alvo)
    assert paginas >= 50
    assert com_veneno >= 25
