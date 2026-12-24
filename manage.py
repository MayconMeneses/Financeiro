"""Ponto de entrada dos comandos administrativos."""

import os
import sys

# Só estes comandos carregam a credencial dona do banco. O servidor nunca a recebe.
COMANDOS_DO_DONO = {"migrar"}


def main() -> None:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    if len(sys.argv) > 1 and sys.argv[1] in COMANDOS_DO_DONO:
        os.environ["FIN_DONO"] = "1"
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
