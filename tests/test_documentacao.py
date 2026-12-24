"""A referência gerada acompanha o código, e os documentos não apontam para o vazio."""

import re

import pytest
from django.conf import settings

from apps.copias import executar
from scripts import documentar
from tests.conftest import entrar
from tests.test_isolamento import rotas

DOCS = settings.BASE_DIR / "docs"
RECUSA = 405


@pytest.mark.parametrize("nome", documentar.DOCUMENTOS)
def test_referencia_esta_em_dia(nome):
    atual = (DOCS / nome).read_text(encoding="utf-8")
    assert atual == documentar.DOCUMENTOS[nome](), "Rode: python scripts/documentar.py"


def test_toda_tabela_tem_descricao():
    assert not re.findall(r"## (\w+)\n\n\n", documentar.tabelas())


@pytest.mark.django_db
def test_metodos_documentados_sao_os_aceitos(ana, monkeypatch):
    # Os botões de cópia chamam outro programa, que gravaria na pasta de cópias de verdade.
    monkeypatch.setattr(executar, "rodar", lambda acao: (True, ""))
    cliente = entrar()[0]
    documentados = {nome: metodos for _, metodos, _, nome in documentar._rotas()}
    # Encerrar o acesso derruba a sessão do próprio teste, por isso fica por último.
    for nome, url in sorted(rotas(), key=lambda r: r[0] == "contas:encerrar_acesso"):
        if nome in {"contas:sair", "dados:excluir"}:  # sem GET; o POST encerraria o acesso
            assert cliente.get(url).status_code == RECUSA
            continue
        aceita = {
            m: getattr(cliente, m.lower())(url).status_code != RECUSA for m in ("GET", "POST")
        }
        assert ", ".join(m for m in aceita if aceita[m]) == documentados[nome], nome


def test_links_entre_documentos_existem():
    for arquivo in [settings.BASE_DIR / "README.md", *DOCS.glob("*.md")]:
        for alvo in re.findall(r"\]\((?!https?://|#)([^)#]+)", arquivo.read_text(encoding="utf-8")):
            assert (arquivo.parent / alvo).exists(), (arquivo.name, alvo)
