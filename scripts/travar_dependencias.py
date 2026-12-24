"""Gera requisitos/*.txt com versões exatas e hashes, ignorando versões recém-publicadas."""

import json
import subprocess
import sys
import tempfile
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

PASTA = Path(__file__).resolve().parent.parent / "requisitos"
DIAS_DE_ESPERA = 7


def resolver(entrada: Path) -> list[tuple[str, str]]:
    limite = (datetime.now(UTC) - timedelta(days=DIAS_DE_ESPERA)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with tempfile.TemporaryDirectory() as tmp:
        relatorio = Path(tmp) / "r.json"
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "--quiet", "--dry-run", "--ignore-installed",
             "--only-binary=:all:", "--uploaded-prior-to", limite,
             "--report", str(relatorio), "-r", str(entrada)],
            check=True,
        )  # fmt: skip
        dados = json.loads(relatorio.read_text(encoding="utf-8"))
    return sorted((i["metadata"]["name"], i["metadata"]["version"]) for i in dados["install"])


def hashes(nome: str, versao: str) -> list[str]:
    with urllib.request.urlopen(f"https://pypi.org/pypi/{nome}/{versao}/json", timeout=30) as r:
        return sorted(u["digests"]["sha256"] for u in json.load(r)["urls"])


for entrada in ("base", "dev"):
    linhas = ["# Gerado por scripts/travar_dependencias.py. Não editar à mão."]
    for nome, versao in resolver(PASTA / f"{entrada}.in"):
        marcas = " \\\n".join(f"    --hash=sha256:{h}" for h in hashes(nome, versao))
        linhas.append(f"{nome}=={versao} \\\n{marcas}")
    (PASTA / f"{entrada}.txt").write_text("\n".join(linhas) + "\n", encoding="utf-8")
    print(entrada, len(linhas) - 1, "pacotes")
