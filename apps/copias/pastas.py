"""Onde ficam as cópias, quais são guardadas e o que se sabe da última. Não depende do Django."""

import json
import os
import re
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from scripts import banco

NOME = re.compile(r"^financeiro-(real|dev|demo|teste)-(\d{8}-\d{6})\.fincopia$")
RECENTES = 3  # sempre guardadas, seja qual for a data


@dataclass(frozen=True)
class Copia:
    caminho: Path
    quando: datetime

    @property
    def nome(self) -> str:
        return self.caminho.name

    @property
    def tamanho(self) -> int:
        return self.caminho.stat().st_size


def pasta(ambiente: str) -> Path:
    return banco.RAIZ / "copias" / ambiente


def novo_nome(ambiente: str, agora: datetime) -> str:
    return f"financeiro-{ambiente}-{agora:%Y%m%d-%H%M%S}.fincopia"


def listar(ambiente: str, onde: Path | None = None) -> list[Copia]:
    """Da mais nova para a mais antiga. Ignora qualquer arquivo que não seja nosso."""
    copias = []
    local = onde or pasta(ambiente)
    for caminho in local.iterdir() if local.is_dir() else ():
        partes = NOME.match(caminho.name)
        if partes and partes[1] == ambiente and caminho.is_file():
            copias.append(Copia(caminho, datetime.strptime(partes[2], "%Y%m%d-%H%M%S")))
    return sorted(copias, key=lambda c: c.quando, reverse=True)


def obter(ambiente: str, nome: str) -> Copia | None:
    """Procura na lista em vez de montar o caminho: um nome inventado nunca sai da pasta."""
    return next((c for c in listar(ambiente) if c.nome == nome), None)


def vencidas(copias: list[Copia], dias: int, meses: int) -> list[Copia]:
    """Guarda as recentes, a última de cada um dos `dias` e a última de cada um dos `meses`.

    Conta só dias e meses em que houve cópia: ficar sem usar o sistema não apaga nada.
    """
    guardar = set(copias[:RECENTES])
    for formato, limite in (("%Y%m%d", dias), ("%Y%m", meses)):
        periodos: dict[str, Copia] = {}
        for copia in copias:
            periodos.setdefault(copia.quando.strftime(formato), copia)
        guardar |= set(list(periodos.values())[:limite])
    return [c for c in copias if c not in guardar]


def limpar(ambiente: str, onde: Path, dias: int, meses: int) -> None:
    for copia in vencidas(listar(ambiente, onde), dias, meses):
        copia.caminho.unlink()


def espaco_livre(onde: Path) -> int:
    return shutil.disk_usage(onde).free


def ler_estado(ambiente: str) -> dict:
    try:
        return json.loads((pasta(ambiente) / "estado.json").read_text(encoding="utf-8"))
    except OSError, ValueError:
        return {}


def anotar(ambiente: str, **campos) -> None:
    """Acrescenta ao estado. Um campo None sai do arquivo."""
    onde = pasta(ambiente)
    onde.mkdir(parents=True, exist_ok=True)
    estado = {k: v for k, v in (ler_estado(ambiente) | campos).items() if v is not None}
    provisorio = onde / f"estado.{os.getpid()}.parcial"
    provisorio.write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")
    provisorio.replace(onde / "estado.json")


def ler_segredos(ambiente: str, *, dono: bool = False) -> dict[str, str]:
    arquivo = banco.SEGREDOS / (f"{ambiente}.dono.env" if dono else f"{ambiente}.env")
    linhas = arquivo.read_text(encoding="utf-8").splitlines()
    return dict(linha.split("=", 1) for linha in linhas if "=" in linha)


def gravar_segredos(ambiente: str, **novos: str) -> None:
    """Troca ou acrescenta valores, de uma vez, sem deixar o arquivo pela metade."""
    arquivo = banco.SEGREDOS / f"{ambiente}.env"
    valores = ler_segredos(ambiente) | novos
    provisorio = arquivo.with_suffix(".parcial")
    provisorio.write_text("".join(f"{k}={v}\n" for k, v in valores.items()), encoding="utf-8")
    provisorio.replace(arquivo)
