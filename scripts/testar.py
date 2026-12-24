"""Roda toda a suíte: três partes simultâneas, cada uma em seu banco, e depois as cópias.

Uso: python scripts/testar.py. Sai com 0 só se todas passarem.
"""

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
# Percursos divididos pelo tempo que levam, para as partes terminarem juntas.
NA_PARTE_2 = [
    f"tests/test_navegador_{nome}.py"
    for nome in ("financas", "planejamento", "relatorios", "importacao")
]
# Criar, restaurar e apagar bancos ocupa o disco e atrasaria as outras: roda depois delas.
COPIAS = "tests/test_copias.py"
# Mede tempo: com as outras partes ao lado, mediria a disputa pelo computador.
TEMPO = "tests/test_importacao_telas.py::test_arquivo_grande_confirma_em_tempo_razoavel"
# Todas juntas cobrem todos os testes, sem repetir nenhum.
PARTES = {
    "1": ["-m", "not navegador", f"--ignore={COPIAS}", f"--deselect={TEMPO}"],
    "2": NA_PARTE_2,
    "3": ["-m", "navegador", *(f"--ignore={arquivo}" for arquivo in [*NA_PARTE_2, COPIAS])],
}
SOZINHA = {"1 (sozinha)": [COPIAS, TEMPO]}


def rodar(nome: str, args: list[str]) -> int:
    r = subprocess.run(
        [sys.executable, "-m", "pytest", "--tb=short", "-rfEs", "-v", "--no-header", *args],
        cwd=RAIZ, env={**os.environ, "FIN_TESTE_PARTE": nome[0], "PYTHONUTF8": "1"},
        capture_output=True, text=True, encoding="utf-8", check=False,
    )  # fmt: skip
    linhas = (r.stdout + r.stderr).strip().splitlines()
    texto = "\n".join(linhas if r.returncode else linhas[-1:])
    print(f"--- Parte {nome}: código de saída {r.returncode} ---\n{texto}", flush=True)
    return r.returncode


def em_fila(partes: dict[str, list[str]]) -> bool:
    """Roda uma depois da outra, até o fim, mesmo que alguma falhe."""
    return any([rodar(nome, args) for nome, args in partes.items()])


if __name__ == "__main__":
    # Dois navegadores ao mesmo tempo disputam memória e disco, e os percursos estouram o tempo.
    comuns = {"1": PARTES["1"]}
    percursos = {nome: PARTES[nome] for nome in ("2", "3")}
    with ThreadPoolExecutor() as filas:
        falhas = list(filas.map(em_fila, [comuns, percursos]))
    raise SystemExit(any([*falhas, em_fila(SOZINHA)]))
