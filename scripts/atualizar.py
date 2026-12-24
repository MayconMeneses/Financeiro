"""Prepara ou atualiza um ambiente. Chamado por instalar.cmd, na instalação e a cada versão nova.

Uso: python scripts/atualizar.py [real | demo | dev]
"""

import os
import socket
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from scripts import banco  # noqa: E402
from scripts.servir import PORTAS  # noqa: E402


def aberto(ambiente: str) -> bool:
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", PORTAS[ambiente])) == 0


def tem_dados(ambiente: str) -> bool:
    resposta = banco.sql("SELECT to_regclass('public.usuario')", f"financeiro_{ambiente}")
    return bool(resposta.strip())


def executar(*comando: str, ambiente: str) -> None:
    subprocess.run(
        [sys.executable, "-X", "utf8", *comando],
        cwd=RAIZ, env={**os.environ, "FIN_AMBIENTE": ambiente}, check=True,
    )  # fmt: skip


def atualizar(ambiente: str) -> None:
    if ambiente not in PORTAS:
        raise SystemExit(f"Ambiente deve ser: {', '.join(PORTAS)}")
    if aberto(ambiente):
        raise SystemExit("O sistema está aberto. Feche a janela dele e tente de novo.")
    banco.preparar()
    if tem_dados(ambiente):
        # Só mexe no banco depois de provar que há como voltar.
        executar("scripts/copia.py", "agora", ambiente, ambiente=ambiente)
        executar("scripts/copia.py", "testar", ambiente, ambiente=ambiente)
    executar("manage.py", "migrar", "--verbosity", "0", ambiente=ambiente)
    print("Pronto. Abra o iniciar.cmd.")


if __name__ == "__main__":
    try:
        atualizar(sys.argv[1] if len(sys.argv) > 1 else "real")
    except subprocess.CalledProcessError:
        raise SystemExit("Não foi possível concluir. Veja a mensagem acima.") from None
