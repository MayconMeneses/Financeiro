"""Restaura uma cópia sempre em um banco novo e só a aceita se for idêntica à origem."""

import os
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

from apps.comprovantes.cifra import decifrar
from apps.copias import pastas
from apps.copias.envelope import CopiaInvalida
from apps.copias.gerar import FalhaNaCopia, abrir, conectar, fazer, programa, resumir
from scripts import banco

RAIZ = Path(__file__).resolve().parent.parent.parent
SERVIDORES = {"real": 8400, "demo": 8401, "dev": 8402}


def _apagar_banco(nome: str) -> None:
    banco.sql(f"DROP DATABASE IF EXISTS {nome} WITH (FORCE)")


def _papel_da_aplicacao(ambiente: str) -> str:
    return pastas.ler_segredos(ambiente)["FIN_BANCO_USUARIO"]


def restaurar_em(ambiente: str, arquivo: Path, chave: str, novo: str) -> dict:
    """Cria o banco `novo`, carrega a cópia e compara cada tabela com o resumo original."""
    dono = pastas.ler_segredos(ambiente, dono=True)["FIN_DONO_USUARIO"]
    with arquivo.open("rb") as origem:
        manifesto, dump = abrir(origem, chave)
        _apagar_banco(novo)
        banco.criar_banco(novo, dono, _papel_da_aplicacao(ambiente))
        try:
            _carregar(ambiente, dump, novo)
            with conectar(ambiente, novo) as conexao:
                restaurado = resumir(conexao)
                _conferir_comprovantes(conexao, manifesto["segredos"]["FIN_CHAVE_COMPROVANTES"])
            if restaurado != manifesto["tabelas"]:
                raise CopiaInvalida("O conteúdo restaurado não é igual ao original.")
        except BaseException:
            _apagar_banco(novo)
            raise
    return manifesto


def _carregar(ambiente: str, dump, novo: str) -> None:
    with tempfile.TemporaryFile() as erros:
        processo = programa(
            ambiente, "pg_restore", "--no-owner", "--no-acl", "--exit-on-error",
            "--single-transaction", "-d", novo,
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=erros,
        )  # fmt: skip
        try:
            for bloco in dump:
                processo.stdin.write(bloco)  # type: ignore[union-attr]
            processo.stdin.close()  # type: ignore[union-attr]
        except OSError:
            pass  # o programa parou antes do fim; o código de saída diz o motivo
        except BaseException:
            # Cópia alterada no meio: encerra antes que a transação possa ser confirmada.
            processo.kill()
            raise
        finally:
            processo.wait()
    if processo.returncode:
        raise CopiaInvalida("O banco recusou o conteúdo da cópia.")


def _conferir_comprovantes(conexao, chave: str) -> None:
    """Abre os mais recentes com a chave que veio na cópia: sem ela, seriam ilegíveis."""
    linhas = conexao.execute(
        "SELECT c.usuario_id, c.resumo, t.cifrado FROM comprovante c "
        "JOIN comprovante_conteudo t ON t.comprovante_id = c.id ORDER BY c.id DESC LIMIT 3"
    )
    for usuario, resumo, cifrado in linhas:
        decifrar(bytes(cifrado), usuario, resumo, chave)


def testar(ambiente: str) -> dict:
    """Restaura a cópia mais nova em um banco temporário, compara e o descarta."""
    copias = pastas.listar(ambiente)
    if not copias:
        raise FalhaNaCopia("Ainda não há cópia para testar.")
    temporario = f"financeiro_{ambiente}_ensaio"
    chave = pastas.ler_segredos(ambiente)["FIN_CHAVE_COPIAS"]
    inicio, agora = time.monotonic(), datetime.now().isoformat(timespec="seconds")
    resultado = {"quando": agora, "arquivo": copias[0].nome, "ok": False}
    try:
        manifesto = restaurar_em(ambiente, copias[0].caminho, chave, temporario)
        resultado |= {
            "ok": True,
            "linhas": sum(quantos for quantos, _ in manifesto["tabelas"].values()),
            "segundos": round(time.monotonic() - inicio, 1),
        }
    finally:
        _apagar_banco(temporario)
        pastas.anotar(ambiente, teste=resultado)
    return resultado


def servidor_aberto(ambiente: str) -> bool:
    if not (porta := SERVIDORES.get(ambiente)):
        return False
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", porta)) == 0


def substituir(ambiente: str, arquivo: Path, chave: str) -> str:
    """Troca o banco atual pelo da cópia. O atual continua guardado, com outro nome."""
    if servidor_aberto(ambiente):
        raise FalhaNaCopia("Feche o sistema antes de restaurar.")
    atual = pastas.ler_segredos(ambiente)["FIN_BANCO_NOME"]
    novo, marca = f"{atual}_novo", datetime.now().strftime("%Y%m%d%H%M%S")
    antigo = f"{atual}_antes_{marca}"
    manifesto = restaurar_em(ambiente, arquivo, chave, novo)
    try:
        if manifesto["ambiente"] != ambiente:
            raise FalhaNaCopia(f"Esta cópia é do ambiente {manifesto['ambiente']}.")
        _migrar(ambiente, novo)
        with conectar(ambiente, atual) as conexao:
            tem_tabelas = conexao.execute("SELECT to_regclass('public.usuario')").fetchone()
        if tem_tabelas and tem_tabelas[0]:
            fazer(ambiente, atual)
    except BaseException:
        _apagar_banco(novo)
        raise
    guardados = pastas.ler_segredos(ambiente)
    banco.sql(
        f"BEGIN; ALTER DATABASE {atual} RENAME TO {antigo}; "
        f"ALTER DATABASE {novo} RENAME TO {atual}; COMMIT;"
    )
    try:
        # As chaves antigas ficam ao lado: sem elas, os comprovantes do banco antigo não abrem.
        copia = banco.SEGREDOS / f"{ambiente}.antes-{marca}.env"
        copia.write_text("".join(f"{k}={v}\n" for k, v in guardados.items()), encoding="utf-8")
        pastas.gravar_segredos(ambiente, **manifesto["segredos"], FIN_CHAVE_COPIAS=chave)
    except OSError:
        banco.sql(
            f"BEGIN; ALTER DATABASE {atual} RENAME TO {novo}; "
            f"ALTER DATABASE {antigo} RENAME TO {atual}; COMMIT;"
        )
        raise
    return antigo


def _migrar(ambiente: str, nome_do_banco: str) -> None:
    """Atualiza uma cópia de versão anterior e devolve as permissões restritas da aplicação."""
    herdadas = {k: v for k, v in os.environ.items() if not k.startswith(("FIN_", "DJANGO_"))}
    proprias = {k: v for k, v in os.environ.items() if k in ("FIN_DADOS", "FIN_BANCO_PORTA")}
    resultado = subprocess.run(  # noqa: S603 - comando fixo do próprio projeto
        [sys.executable, str(RAIZ / "manage.py"), "migrar", "--verbosity", "0"],
        env=herdadas | proprias
        | {"FIN_AMBIENTE": ambiente, "FIN_DONO": "1", "FIN_BANCO_NOME": nome_do_banco},
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
    )  # fmt: skip
    if resultado.returncode:
        raise FalhaNaCopia("Não consegui atualizar a cópia para a versão atual do sistema.")


def bancos_antigos(ambiente: str) -> list[str]:
    atual = pastas.ler_segredos(ambiente)["FIN_BANCO_NOME"]
    nomes = banco.sql("SELECT datname FROM pg_database").splitlines()
    return sorted(n for n in nomes if n.startswith(f"{atual}_antes_"))


def apagar_bancos_antigos(ambiente: str) -> None:
    for nome in bancos_antigos(ambiente):
        _apagar_banco(nome)
    for arquivo in banco.SEGREDOS.glob(f"{ambiente}.antes-*.env"):
        arquivo.unlink()


def teste_vencido(ambiente: str, prazo: timedelta) -> bool:
    teste = pastas.ler_estado(ambiente).get("teste") or {}
    if not teste.get("ok"):
        return True
    return datetime.fromisoformat(teste["quando"]) + prazo < datetime.now()
