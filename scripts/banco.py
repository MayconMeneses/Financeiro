"""Administra a instância própria do PostgreSQL: preparar, iniciar, parar e estado.

Só usa a pasta C:\\FinanceiroDados e a porta 5434. Não acessa outras instâncias.
"""

import base64
import getpass
import os
import secrets
import subprocess
import sys
from pathlib import Path

NO_WINDOWS = os.name == "nt"
SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
BIN = Path(os.environ.get("FIN_PG_BIN", r"C:\Program Files\PostgreSQL\18\bin"))
RAIZ = Path(os.environ.get("FIN_DADOS", r"C:\FinanceiroDados"))
CLUSTER = RAIZ / "banco"
SEGREDOS = RAIZ / "segredos"
LOGS = RAIZ / "logs"
PORTA = os.environ.get("FIN_BANCO_PORTA", "5434")
# Um servidor só precisa do ambiente real.
AMBIENTES = tuple(os.environ.get("FIN_AMBIENTES", "real,dev,demo,teste").split(","))
# Um banco por parte da suíte, para rodarem ao mesmo tempo sem se misturar.
BANCOS_DE_TESTE = ("financeiro_teste", "financeiro_teste_2", "financeiro_teste_3")

CONFIGURACAO = f"""
# --- Financeiro ---
listen_addresses = '127.0.0.1'
port = {PORTA}
max_connections = 25
shared_buffers = 64MB
work_mem = 4MB
maintenance_work_mem = 32MB
max_wal_size = 256MB
password_encryption = 'scram-sha-256'
timezone = 'America/Sao_Paulo'
""" + ("" if NO_WINDOWS else "unix_socket_directories = ''\n")


def executavel(programa: str) -> str:
    return str(BIN / (f"{programa}.exe" if NO_WINDOWS else programa))


def pg(programa: str, *args: str, **kw) -> subprocess.CompletedProcess:
    return subprocess.run([executavel(programa), *args], check=kw.pop("check", True), **kw)


def restringir_pasta() -> None:
    """Remove a herança de C:\\, que daria acesso a qualquer usuário da máquina."""
    if not NO_WINDOWS:
        RAIZ.chmod(0o700)
        return
    subprocess.run(
        ["icacls", str(RAIZ), "/inheritance:r", "/grant:r", f"{getpass.getuser()}:(OI)(CI)F",
         "/grant:r", "*S-1-5-18:(OI)(CI)F"],
        check=True, stdout=subprocess.DEVNULL,
    )  # fmt: skip


def rodando() -> bool:
    r = pg("pg_ctl", "status", "-D", str(CLUSTER), check=False, stdout=subprocess.DEVNULL)
    return r.returncode == 0


def iniciar() -> None:
    if rodando():
        return
    # Sem console próprio nem saída herdada: fechar a janela do sistema não derruba o banco.
    pg(
        "pg_ctl", "start", "-w", "-D", str(CLUSTER), "-l", str(LOGS / "postgres.log"),
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=SEM_JANELA,
    )  # fmt: skip


def parar() -> None:
    if rodando():
        pg("pg_ctl", "stop", "-w", "-m", "fast", "-D", str(CLUSTER), stdout=subprocess.DEVNULL)


def sql(comandos: str, banco: str = "postgres") -> str:
    senha = (SEGREDOS / "administrador_banco.txt").read_text(encoding="utf-8").strip()
    r = pg(
        "psql", "-X", "-q", "-At", "-v", "ON_ERROR_STOP=1", "-h", "127.0.0.1", "-p", PORTA,
        "-U", "fin_administrador", "-d", banco,
        input=comandos, encoding="utf-8", errors="replace", capture_output=True, check=False,
        env={**os.environ, "PGPASSWORD": senha, "PGCLIENTENCODING": "UTF8"},
    )  # fmt: skip
    if r.returncode:
        raise SystemExit(f"Falha no banco {banco}: {r.stderr.strip()}")
    return r.stdout.strip()


def criar_banco(banco: str, dono: str, app: str) -> None:
    """Banco vazio em que só o dono altera tabelas e o papel da aplicação só conecta."""
    sql(f"CREATE DATABASE {banco} OWNER {dono};\n"
        f"REVOKE ALL ON DATABASE {banco} FROM PUBLIC;\n"
        f"GRANT CONNECT ON DATABASE {banco} TO {app};\n")  # fmt: skip
    sql(f"REVOKE ALL ON SCHEMA public FROM PUBLIC; GRANT USAGE ON SCHEMA public TO {app};", banco)


def criar_ambiente(nome: str) -> None:
    """Cria banco, dono das migrações e papel restrito da aplicação. Repetir não altera nada."""
    if (SEGREDOS / f"{nome}.env").exists():
        return
    banco, dono, app = f"financeiro_{nome}", f"fin_dono_{nome}", f"fin_app_{nome}"
    senha_dono, senha_app = secrets.token_hex(24), secrets.token_hex(24)
    papel = "LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE"
    sql(f"CREATE ROLE {dono} {papel} PASSWORD '{senha_dono}';\n"
        f"CREATE ROLE {app} {papel} PASSWORD '{senha_app}';\n")  # fmt: skip
    criar_banco(banco, dono, app)
    (SEGREDOS / f"{nome}.dono.env").write_text(
        f"FIN_DONO_USUARIO={dono}\nFIN_DONO_SENHA={senha_dono}\n", encoding="utf-8"
    )
    (SEGREDOS / f"{nome}.env").write_text(
        f"FIN_CHAVE_SECRETA={secrets.token_urlsafe(64)}\n"
        f"FIN_BANCO_NOME={banco}\nFIN_BANCO_PORTA={PORTA}\n"
        f"FIN_BANCO_USUARIO={app}\nFIN_BANCO_SENHA={senha_app}\n",
        encoding="utf-8",
    )


def criar_bancos_de_teste() -> None:
    """Usam os mesmos papéis do ambiente de teste. Repetir não altera nada."""
    existentes = sql("SELECT datname FROM pg_database").splitlines()
    for banco in BANCOS_DE_TESTE:
        if banco in existentes:
            continue
        criar_banco(banco, "fin_dono_teste", "fin_app_teste")


def completar_segredos(nome: str) -> None:
    """Acrescenta chaves criadas em versões novas. Nunca troca uma chave existente."""
    arquivo = SEGREDOS / f"{nome}.env"
    if "FIN_CHAVE_COMPROVANTES=" not in arquivo.read_text(encoding="utf-8"):
        chave = base64.b64encode(secrets.token_bytes(32)).decode()
        with arquivo.open("a", encoding="utf-8") as f:
            f.write(f"FIN_CHAVE_COMPROVANTES={chave}\n")
    if "FIN_CHAVE_COPIAS=" not in arquivo.read_text(encoding="utf-8"):
        # 160 bits em letras e números, no formato de apps/copias/envelope.py.
        texto = base64.b32encode(secrets.token_bytes(20)).decode()
        chave = "-".join(texto[i : i + 4] for i in range(0, 32, 4))
        with arquivo.open("a", encoding="utf-8") as f:
            f.write(f"FIN_CHAVE_COPIAS={chave}\n")


def preparar() -> None:
    RAIZ.mkdir(exist_ok=True)
    restringir_pasta()
    for pasta in (SEGREDOS, LOGS):
        pasta.mkdir(exist_ok=True)
    if not (CLUSTER / "PG_VERSION").exists():
        arquivo_senha = SEGREDOS / "administrador_banco.txt"
        arquivo_senha.write_text(secrets.token_hex(24), encoding="utf-8")
        pg("initdb", "-D", str(CLUSTER), "-U", "fin_administrador", "--pwfile", str(arquivo_senha),
           "--auth=scram-sha-256", "--encoding=UTF8", "--locale=C", "--locale-provider=icu",
           "--icu-locale=pt-BR", stdout=subprocess.DEVNULL)  # fmt: skip
        with (CLUSTER / "postgresql.conf").open("a", encoding="utf-8") as f:
            f.write(CONFIGURACAO)
    iniciar()
    for nome in AMBIENTES:
        criar_ambiente(nome)
        completar_segredos(nome)
    if "teste" in AMBIENTES:
        criar_bancos_de_teste()


def estado() -> None:
    print("em execução" if rodando() else "parado")


if __name__ == "__main__":
    acoes = {"preparar": preparar, "iniciar": iniciar, "parar": parar, "estado": estado}
    if len(sys.argv) != 2 or sys.argv[1] not in acoes:
        raise SystemExit(f"Uso: python scripts/banco.py [{' | '.join(acoes)}]")
    acoes[sys.argv[1]]()
    if sys.argv[1] != "estado":
        estado()
