"""Gera a referência do banco e das rotas a partir do código. Uso: python scripts/documentar.py"""

import os
import sys
from collections.abc import Iterator
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
AVISO = "Gerado por `scripts/documentar.py`. Não edite: rode o comando de novo.\n"
METODOS = ("GET", "POST")

# Só para as tabelas cujo nome não basta e que não têm descrição no próprio modelo.
TABELAS = {
    "usuario": "Quem entra no sistema. A senha fica só como resumo Argon2id.",
    "codigo_recuperacao": "Códigos de uso único para voltar a entrar. Só o resumo é guardado.",
    "categoria": "Categorias e subcategorias, com a marca de essencial.",
    "configuracao": "Saldo inicial, renda de referência e metas de cada pessoa.",
    "receita": "O que se espera receber. Não altera o saldo.",
    "recebimento": "O que entrou de verdade.",
    "compra_cartao": "Obrigação criada na data da compra. Não altera o saldo.",
    "parcela": "Parte de uma compra em uma fatura.",
    "ajuste_fatura": "Valores da fatura que não são uma compra: juros, créditos, não detalhados.",
    "linha_importacao": "Linhas lidas do arquivo, aguardando a confirmação.",
    "recorrencia": "Regra que cria contas e compras que se repetem.",
    "despesa": "Conta a pagar. Não altera o saldo.",
    "pagamento_despesa": "O que foi pago de verdade.",
    "comprovante_conteudo": "O arquivo do comprovante, cifrado.",
}


def _iniciar() -> None:
    sys.path.insert(0, str(RAIZ))
    os.environ.setdefault("FIN_AMBIENTE", "teste")
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    import django

    django.setup()


def _metodos(funcao) -> str:
    """Procura a lista guardada pelos decoradores require_* em cada camada da função."""
    while funcao:
        for celula in funcao.__closure__ or ():
            valor = celula.cell_contents
            if isinstance(valor, list | tuple) and valor and set(valor) <= {*METODOS, "HEAD"}:
                return ", ".join(m for m in METODOS if m in valor)
        funcao = getattr(funcao, "__wrapped__", None)
    return ", ".join(METODOS)


def _rotas() -> Iterator[tuple[str, str, str, str]]:
    from django.urls import get_resolver

    for grupo in get_resolver().url_patterns:
        for rota in grupo.url_patterns:
            endereco = f"/{grupo.pattern}{rota.pattern}"
            livre = not getattr(rota.callback, "login_required", True)
            nome = f"{grupo.namespace}:{rota.name}"
            yield endereco, _metodos(rota.callback), "Livre" if livre else "Com login", nome


def rotas() -> str:
    linhas = [
        "# Rotas\n",
        AVISO,
        "O sistema não tem API pública. São páginas e formulários para o navegador, com sessão.\n",
        "- **Entrada:** formulários comuns (`application/x-www-form-urlencoded` ou `multipart`).",
        "- **Resposta:** HTML. As exceções são `/saude/`, `/despesas/sugestao/` e o manifesto,"
        " em JSON, e os arquivos baixados.",
        "- **Login:** sem ele, a rota leva a `/conta/entrar/`.",
        "- **CSRF:** todo `POST` sem o código do formulário recebe 403.",
        "- **Dono:** um registro de outra pessoa responde 404, como se não existisse.",
        "- **Erros:** dados inválidos devolvem o formulário com a mensagem no campo, sem gravar."
        " Quando a tela pede a senha, a resposta é 422; com tentativas demais, 429.",
        "- **Repetição:** reenviar o mesmo formulário financeiro não grava duas vezes.\n",
        "| Endereço | Método | Acesso | Nome |",
        "|---|---|---|---|",
    ]
    linhas += [f"| `{e}` | {m} | {a} | `{n}` |" for e, m, a, n in _rotas()]
    return "\n".join(linhas) + "\n"


def _descricao(modelo) -> str:
    texto = (modelo.__doc__ or "").strip()
    if texto.startswith(f"{modelo.__name__}("):  # texto automático do Django
        texto = ""
    return TABELAS.get(modelo._meta.db_table) or texto.replace("\n\n", " ").replace("\n", " ")


def _coluna(campo) -> str:
    from django.db import connection

    detalhes = [str(campo.db_type(connection))]
    if campo.remote_field:
        detalhes.append(f"→ `{campo.related_model._meta.db_table}`")
    if campo.unique:
        detalhes.append("único")
    if campo.null:
        detalhes.append("opcional")
    return f"| `{campo.column}` | {', '.join(detalhes)} |"


def _tabela(modelo, permissoes: dict[str, str]) -> list[str]:
    meta = modelo._meta
    linhas = [f"## {meta.db_table}\n", f"{_descricao(modelo)}\n"]
    if aviso := permissoes.get(meta.db_table):
        linhas.append(f"**{aviso}**\n")
    linhas += ["| Coluna | Tipo |", "|---|---|"]
    linhas += [_coluna(c) for c in meta.local_fields]
    nomes = sorted(r.name for r in [*meta.constraints, *meta.indexes])
    if nomes:
        linhas.append("\nRestrições e índices: " + ", ".join(f"`{n}`" for n in nomes) + ".")
    return [*linhas, ""]


def tabelas() -> str:
    from django.apps import apps

    from apps.nucleo.management.commands.migrar import SOMENTE_INCLUSAO

    permissoes = dict.fromkeys(SOMENTE_INCLUSAO, "A aplicação só pode incluir e ler.")
    modelos = [m for m in apps.get_models() if m.__module__.startswith("apps.")]
    linhas = [
        "# Estrutura do banco\n",
        AVISO,
        "- **Valores:** sempre inteiros, em centavos. Nunca números com vírgula flutuante.",
        "- **Dono:** toda tabela de dados pessoais leva a `usuario`, direta ou indiretamente.",
        "- **Papéis:** o dono cria e altera tabelas, só durante `migrar`. A aplicação usa um"
        " papel sem poder de criar, alterar ou excluir tabelas.",
        "- **Exclusão de conta:** feita pela função `excluir_conta`, que pertence ao dono do"
        " banco. É o único caminho para apagar tabelas de histórico.",
        "- **Migrações:** ficam em `apps/*/migrations`, numeradas, e são aplicadas por"
        " `manage.py migrar`.",
        "- **Do próprio Django:** `django_migrations`, `django_content_type`, `auth_permission`,"
        " `auth_group` e ligações. Não têm dados financeiros.\n",
    ]
    for modelo in sorted(modelos, key=lambda m: m._meta.db_table):
        linhas += _tabela(modelo, permissoes)
    return "\n".join(linhas).rstrip() + "\n"


DOCUMENTOS = {"referencia-rotas.md": rotas, "referencia-banco.md": tabelas}

if __name__ == "__main__":
    _iniciar()
    for nome, gerar in DOCUMENTOS.items():
        (RAIZ / "docs" / nome).write_text(gerar(), encoding="utf-8", newline="\n")
        print(f"docs/{nome}")
