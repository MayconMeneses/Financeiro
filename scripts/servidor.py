"""Entrada do contêiner: banco, atualização e sistema no mesmo lugar, sem outros serviços.

Se a versão mudou, copia os dados, testa a cópia e só então atualiza o banco.
"""

import os
import signal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import atualizar, banco, servir  # noqa: E402

VERSAO = os.environ.get("FIN_VERSAO", "")
MARCA = banco.RAIZ / "versao.txt"


def encerrar(*_args) -> None:
    raise SystemExit(0)


def main() -> None:
    os.umask(0o077)
    signal.signal(signal.SIGTERM, encerrar)
    # O contêiner acabou de abrir: nenhum banco está rodando. Um registro que sobrou de uma
    # queda pode apontar para outro processo com o mesmo número e impedir o início.
    (banco.CLUSTER / "postmaster.pid").unlink(missing_ok=True)
    try:
        if not VERSAO or not MARCA.exists() or MARCA.read_text(encoding="utf-8") != VERSAO:
            atualizar.atualizar("real")
            MARCA.write_text(VERSAO, encoding="utf-8")
        sys.argv[1:] = ["real"]
        servir.main()
    finally:
        banco.parar()


if __name__ == "__main__":
    main()
