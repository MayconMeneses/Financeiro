"""Inicia o banco e o sistema. Uso: python scripts/servir.py [real | demo | dev]"""

import os
import subprocess
import sys
from pathlib import Path
from threading import Thread
from time import sleep

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent)]
import banco  # noqa: E402

ESPERA = 15 * 60  # de quanto em quanto tempo verifica se há algo novo a copiar
PORTAS = {"real": 8400, "demo": 8401, "dev": 8402}

# Envios de até 12 MB, mantidos na memória para o comprovante não ficar aberto em disco.
LIMITES = {"max_request_body_size": 12 * 1024 * 1024, "inbuf_overflow": 13 * 1024 * 1024}


def rede(porta: int, *, https: bool, prefixo: str) -> dict:
    """Sem HTTPS, só este computador. Com HTTPS, só atrás de um servidor web que o encerra."""
    if not https:
        # Os dois endereços locais: o Windows costuma tentar localhost por IPv6 primeiro.
        return {"listen": f"127.0.0.1:{porta} [::1]:{porta}"}
    return {
        "listen": f"0.0.0.0:{porta}",
        "url_prefix": prefixo,
        # O endereço de quem visita vem do servidor web. Sem isso, todos pareceriam um só,
        # e o limite de tentativas de um bloquearia os outros.
        "trusted_proxy": "*",
        "trusted_proxy_count": 1,
        "trusted_proxy_headers": {"x-forwarded-for", "x-forwarded-proto"},
        "clear_untrusted_proxy_headers": True,
    }


def copiar_sempre(ambiente: str) -> None:
    """Cópias em outro processo, com o papel dono do banco. Falhas ficam anotadas na tela."""
    comando = [sys.executable, "-X", "utf8", str(Path(__file__).with_name("copia.py"))]
    acao = "ao-abrir"
    while True:
        with (banco.LOGS / "copias.log").open("a", encoding="utf-8") as erros:
            subprocess.run(
                [*comando, acao, ambiente], check=False, creationflags=banco.SEM_JANELA,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=erros,
            )  # fmt: skip
        acao = "automatico"
        sleep(ESPERA)


def main() -> None:
    ambiente = sys.argv[1] if len(sys.argv) > 1 else "real"
    if ambiente not in PORTAS:
        raise SystemExit(f"Ambiente deve ser: {', '.join(PORTAS)}")
    os.environ["FIN_AMBIENTE"] = ambiente
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
    os.environ.pop("FIN_DONO", None)
    banco.iniciar()

    import django
    from django.conf import settings
    from django.core.management import call_command

    django.setup()
    if ambiente != "dev":
        call_command("collectstatic", interactive=False, verbosity=0)

    from waitress import serve

    from apps.assinaturas.rotina import conferir_sempre
    from apps.central.rotina import atualizar_sempre
    from apps.contas.sessoes import SessionStore
    from apps.copias.situacao import AUTOMATICOS
    from apps.nucleo.retencao import limpar_vencidos
    from config.wsgi import application

    SessionStore.clear_expired()
    limpar_vencidos()
    if ambiente in AUTOMATICOS:
        Thread(target=copiar_sempre, args=(ambiente,), daemon=True).start()
    if settings.COBRANCA_LIGADA:
        Thread(target=conferir_sempre, daemon=True).start()
    if settings.CENTRAL_LIGADA:
        Thread(target=atualizar_sempre, daemon=True).start()
    porta = PORTAS[ambiente]
    print(f"Financeiro ({ambiente}) em http://localhost:{porta}  |  Ctrl+C encerra", flush=True)
    acesso = rede(porta, https=settings.HTTPS, prefixo=settings.PREFIXO)
    serve(application, threads=4, ident=None, **acesso, **LIMITES)


if __name__ == "__main__":
    main()
