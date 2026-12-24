"""Confere o tipo real do arquivo e o entrega ao leitor isolado, com tempo máximo."""

import json
import os
import subprocess
import sys
from pathlib import Path

from apps.caixa.servicos import OperacaoInvalida

LEITOR = Path(__file__).with_name("leitor_isolado.py")
TAMANHO_MAXIMO = 5 * 1024 * 1024
SEGUNDOS = 30
HERDADAS = ("SYSTEMROOT", "SYSTEMDRIVE", "TEMP", "TMP")  # nada de senhas ou chaves


def formato_de(nome: str, dados: bytes) -> str:
    """O conteúdo precisa combinar com a extensão."""
    extensao = nome.rsplit(".", 1)[-1].lower() if "." in nome else ""
    if extensao == "pdf" and dados.startswith(b"%PDF-"):
        return "pdf"
    if extensao == "xlsx" and dados.startswith(b"PK\x03\x04"):
        return "xlsx"
    if extensao in ("csv", "txt") and not dados.startswith((b"%PDF-", b"PK\x03\x04")):
        return "csv"
    raise OperacaoInvalida("Envie um arquivo CSV, XLSX ou PDF válido.")


def ler(nome: str, dados: bytes) -> tuple[str, list[list[str]], str]:
    """Devolve formato, linhas de texto e aviso. Nada do conteúdo vai para o log."""
    if not dados or len(dados) > TAMANHO_MAXIMO:
        raise OperacaoInvalida("O arquivo precisa ter até 5 MB e não pode estar vazio.")
    formato = formato_de(nome, dados)
    ambiente = {n: os.environ[n] for n in HERDADAS if n in os.environ}
    try:
        processo = subprocess.run(  # noqa: S603 - comando fixo; o arquivo só entra como dado
            [sys.executable, "-I", str(LEITOR), formato],
            input=dados, capture_output=True, timeout=SEGUNDOS, env=ambiente, check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )  # fmt: skip
        saida = json.loads(processo.stdout)
    except subprocess.TimeoutExpired as erro:
        raise OperacaoInvalida("O arquivo demorou demais para ser lido.") from erro
    except (subprocess.CalledProcessError, ValueError) as erro:
        raise OperacaoInvalida("Não consegui ler o arquivo.") from erro
    if "erro" in saida:
        raise OperacaoInvalida(saida["erro"])
    return formato, saida["linhas"], saida["aviso"]
