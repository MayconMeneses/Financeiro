"""Faz a cópia cifrada: conteúdo do banco, chaves dos comprovantes e um resumo de cada tabela."""

import json
import os
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from datetime import datetime
from itertools import chain
from pathlib import Path
from typing import BinaryIO

import psycopg
from psycopg import sql

from apps.copias import pastas
from apps.copias.envelope import Cifrador, CopiaInvalida, decifrar
from scripts import banco

ESPACO_MINIMO = 1024**3
# Quem restaurar entra de novo com a senha: acessos abertos não vão para a cópia.
SEM_CONTEUDO = ("sessao",)
TRAVA = 5_434_002


class FalhaNaCopia(Exception):
    """A mensagem pode ser mostrada ao usuário."""


def conectar(ambiente: str, nome_do_banco: str) -> psycopg.Connection:
    dono = pastas.ler_segredos(ambiente, dono=True)
    return psycopg.connect(
        host="127.0.0.1", port=banco.PORTA, dbname=nome_do_banco, connect_timeout=10,
        user=dono["FIN_DONO_USUARIO"], password=dono["FIN_DONO_SENHA"],
        options="-c timezone=UTC -c datestyle=ISO -c bytea_output=hex",
    )  # fmt: skip


def programa(ambiente: str, nome: str, *args: str, **kw) -> subprocess.Popen:
    """Programa do PostgreSQL com o papel dono. A senha vai pelo ambiente, não pelo comando."""
    dono = pastas.ler_segredos(ambiente, dono=True)
    return subprocess.Popen(  # noqa: S603 - programa fixo, sem entrada do usuário
        [str(banco.BIN / f"{nome}.exe"), "-h", "127.0.0.1", "-p", banco.PORTA,
         "-U", dono["FIN_DONO_USUARIO"], *args],
        env={**os.environ, "PGPASSWORD": dono["FIN_DONO_SENHA"]},
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        **kw,
    )  # fmt: skip


def resumir(conexao: psycopg.Connection) -> dict[str, list]:
    """Quantidade de linhas e resumo do conteúdo inteiro de cada tabela."""
    tabelas = conexao.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
    ).fetchall()
    resumo = {}
    for (tabela,) in tabelas:
        if tabela in SEM_CONTEUDO:
            continue
        consulta = sql.SQL(
            "SELECT count(*), md5(coalesce(string_agg(h, '' ORDER BY h COLLATE \"C\"), '')) "
            "FROM (SELECT md5(t::text) AS h FROM {} AS t) AS linhas"
        ).format(sql.Identifier(tabela))
        linha = conexao.execute(consulta).fetchone()
        resumo[tabela] = list(linha or ())
    return resumo


def ultimo_evento(conexao: psycopg.Connection) -> int:
    """Muda a cada operação gravada: serve para saber se há algo novo a copiar."""
    linha = conexao.execute("SELECT coalesce(max(id), 0) FROM auditoria_evento").fetchone()
    return linha[0] if linha else 0


def fazer(ambiente: str, nome_do_banco: str = "") -> pastas.Copia:
    """Grava, relê o arquivo inteiro e só então o considera uma cópia."""
    segredos = pastas.ler_segredos(ambiente)
    nome_do_banco = nome_do_banco or segredos["FIN_BANCO_NOME"]
    onde = pastas.pasta(ambiente)
    onde.mkdir(parents=True, exist_ok=True)
    with conectar(ambiente, nome_do_banco) as conexao:
        conexao.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        conexao.read_only = True
        travou = conexao.execute("SELECT pg_try_advisory_xact_lock(%s)", [TRAVA]).fetchone()
        if not travou or not travou[0]:
            raise FalhaNaCopia("Já existe uma cópia em andamento. Espere ela terminar.")
        for sobra in onde.glob("*.fincopia.parcial"):
            sobra.unlink()  # restos de uma cópia interrompida
        tamanho = conexao.execute("SELECT pg_database_size(current_database())").fetchone()
        if pastas.espaco_livre(onde) < ESPACO_MINIMO + (tamanho[0] if tamanho else 0):
            raise FalhaNaCopia("Falta espaço no disco para guardar uma cópia nova.")
        agora = datetime.now()
        evento = ultimo_evento(conexao)
        manifesto = {
            "ambiente": ambiente,
            "feita_em": agora.isoformat(timespec="seconds"),
            "tabelas": resumir(conexao),
            "segredos": {k: segredos[k] for k in ("FIN_CHAVE_SECRETA", "FIN_CHAVE_COMPROVANTES")},
        }
        final = onde / pastas.novo_nome(ambiente, agora)
        if final.exists():
            raise FalhaNaCopia("Uma cópia acabou de ser feita.")
        parcial = final.with_name(final.name + ".parcial")
        chave = segredos["FIN_CHAVE_COPIAS"]
        try:
            with parcial.open("xb") as destino:
                _gravar(destino, chave, manifesto, conexao, ambiente, nome_do_banco)
                destino.flush()
                os.fsync(destino.fileno())
            conferir(parcial, chave)
            parcial.replace(final)
        finally:
            parcial.unlink(missing_ok=True)
    pastas.anotar(
        ambiente,
        ultima={"arquivo": final.name, "quando": manifesto["feita_em"], "evento": evento},
        erro=None,
    )
    return pastas.Copia(final, agora.replace(microsecond=0))


def _gravar(destino, chave, manifesto, conexao, ambiente, nome_do_banco) -> None:
    """O dump usa o mesmo instante do resumo e nunca passa aberto pelo disco."""
    instante = conexao.execute("SELECT pg_export_snapshot()").fetchone()[0]
    cifrador = Cifrador(destino, chave)
    texto = json.dumps(manifesto).encode()
    cifrador.escrever(len(texto).to_bytes(8, "big") + texto)
    with tempfile.TemporaryFile() as erros:
        processo = programa(
            ambiente, "pg_dump", "-Fc", "--no-owner", "--no-acl", f"--snapshot={instante}",
            *(f"--exclude-table-data={t}" for t in SEM_CONTEUDO), "-d", nome_do_banco,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=erros,
        )  # fmt: skip
        with processo:
            while dados := processo.stdout.read(1024 * 1024):  # type: ignore[union-attr]
                cifrador.escrever(dados)
        if processo.returncode:
            raise FalhaNaCopia("O banco não conseguiu gerar a cópia.")
    cifrador.encerrar()


def abrir(origem: BinaryIO, chave: str) -> tuple[dict, Iterator[bytes]]:
    """Devolve o resumo e o restante do conteúdo, que é o dump."""
    blocos = decifrar(origem, chave)
    inicio = b""
    for bloco in blocos:
        inicio += bloco
        tamanho = 8 + int.from_bytes(inicio[:8], "big")
        if len(inicio) >= max(8, tamanho):
            return json.loads(inicio[8:tamanho]), chain([inicio[tamanho:]], blocos)
    raise CopiaInvalida("A cópia está vazia.")


def conferir(arquivo: Path, chave: str) -> dict:
    """Relê tudo: confirma que está inteiro e que a chave abre."""
    with arquivo.open("rb") as origem:
        manifesto, dump = abrir(origem, chave)
        for _ in dump:
            pass
    return manifesto


def enviar_para_fora(ambiente: str, copia: pastas.Copia, dias: int, meses: int) -> None:
    """Repete a cópia no destino escolhido pelo dono, como um pendrive. Já sai cifrada."""
    segredos = pastas.ler_segredos(ambiente)
    if not (destino := segredos.get("FIN_COPIAS_DESTINO", "")):
        return
    agora = datetime.now().isoformat(timespec="seconds")
    try:
        parcial = Path(destino) / f"{copia.nome}.parcial"
        shutil.copyfile(copia.caminho, parcial)
        conferir(parcial, segredos["FIN_CHAVE_COPIAS"])
        parcial.replace(Path(destino) / copia.nome)
        pastas.limpar(ambiente, Path(destino), dias, meses)
    except OSError, CopiaInvalida:
        texto = "O destino de fora não estava disponível. Conecte-o e faça uma cópia."
        pastas.anotar(ambiente, fora_erro={"quando": agora, "texto": texto})
    else:
        pastas.anotar(ambiente, fora={"quando": agora, "arquivo": copia.nome}, fora_erro=None)
