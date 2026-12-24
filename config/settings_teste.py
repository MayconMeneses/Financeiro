"""Testes sempre usam um banco financeiro_teste, qualquer que seja o ambiente do terminal."""

import os

os.environ["FIN_AMBIENTE"] = "teste"
os.environ["FIN_DONO"] = "1"  # só para recriar as tabelas; os testes usam o papel da aplicação

from config.settings import *  # noqa: E402, F403

# scripts/testar.py roda cada parte da suíte no próprio banco.
for _conexao_de_teste in DATABASES.values():  # noqa: F405
    _conexao_de_teste["NAME"] = {
        "1": "financeiro_teste", "2": "financeiro_teste_2", "3": "financeiro_teste_3",
    }[os.environ.get("FIN_TESTE_PARTE", "1")]  # fmt: skip
    # As três partes dividem as 25 conexões do banco: nenhuma fica guardada entre pedidos.
    _conexao_de_teste["CONN_MAX_AGE"] = 0
    # Dado de teste não precisa sobreviver a uma queda de energia. Travas e regras não mudam.
    _conexao_de_teste["OPTIONS"] = {
        **_conexao_de_teste["OPTIONS"],
        "options": _conexao_de_teste["OPTIONS"]["options"] + " -c synchronous_commit=off",
    }

# Mesmo algoritmo com custo menor. Os parâmetros de produção têm teste próprio.
PASSWORD_HASHERS = ["tests.senha_rapida.Argon2idRapido"]
