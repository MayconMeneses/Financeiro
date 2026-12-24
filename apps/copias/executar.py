"""Chama scripts/copia.py em outro processo: o servidor nunca recebe a senha do dono do banco."""

import subprocess
import sys

from django.conf import settings

from config.ambiente import AMBIENTE

SEGUNDOS = 600


def rodar(acao: str) -> tuple[bool, str]:
    """Só ações fixas, definidas no código. Devolve se deu certo e o motivo da falha."""
    comando = [sys.executable, "-X", "utf8", str(settings.BASE_DIR / "scripts" / "copia.py")]
    try:
        processo = subprocess.run(  # noqa: S603 - comando fixo, sem entrada do usuário
            [*comando, acao, AMBIENTE],
            stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", timeout=SEGUNDOS,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=False,
        )  # fmt: skip
    except subprocess.TimeoutExpired:
        return False, "A cópia demorou demais e foi interrompida."
    if processo.returncode == 0:
        return True, ""
    ultima = (processo.stderr.strip().splitlines() or [""])[-1]
    conhecida = ultima.startswith("Não foi possível: ")
    return False, ultima if conhecida else "A operação com as cópias falhou."
