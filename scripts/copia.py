"""Cópias de segurança pelo terminal.

Uso: python scripts/copia.py AÇÃO [ambiente] [valor]     (ambiente: real, demo ou dev)

  agora        faz uma cópia, repete no destino de fora e apaga as vencidas
  testar       restaura a cópia mais nova em um banco temporário e compara tudo
  listar       mostra as cópias deste computador
  chave        mostra a chave de recuperação, para guardar fora do computador
  destino      define uma segunda pasta, por exemplo: copia.py destino real E:\\Copias
  restaurar    troca os dados atuais pelos de uma cópia: copia.py restaurar real
  descartar    apaga os bancos antigos deixados por restaurações
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from apps.copias import pastas, restaurar, rotina  # noqa: E402
from apps.copias.envelope import CopiaInvalida  # noqa: E402
from apps.copias.gerar import FalhaNaCopia  # noqa: E402
from scripts import banco  # noqa: E402


def agora(ambiente: str, _valor: str) -> None:
    copia = rotina.copiar(ambiente)
    print(f"Cópia feita e conferida: {copia.caminho}")


def testar(ambiente: str, _valor: str) -> None:
    r = restaurar.testar(ambiente)
    print(f"Restauração testada: {r['arquivo']}, {r['linhas']} linhas iguais, {r['segundos']} s.")


def listar(ambiente: str, _valor: str) -> None:
    for copia in pastas.listar(ambiente):
        print(f"{copia.quando:%d/%m/%Y %H:%M}  {copia.tamanho / 1024:>9.0f} KB  {copia.nome}")


def chave(ambiente: str, _valor: str) -> None:
    print(pastas.ler_segredos(ambiente)["FIN_CHAVE_COPIAS"])
    pastas.anotar(ambiente, chave_vista=True)


def destino(ambiente: str, valor: str) -> None:
    if not valor or not Path(valor).is_dir():
        raise FalhaNaCopia("Informe uma pasta que exista.")
    escolhida = Path(valor).resolve()
    pastas.gravar_segredos(ambiente, FIN_COPIAS_DESTINO=str(escolhida))
    print(f"As próximas cópias também irão para {escolhida}.")
    if escolhida.anchor.lower() == banco.RAIZ.resolve().anchor.lower():
        print("Atenção: é o mesmo disco. Se ele falhar, as duas cópias se perdem.")


def restaurar_copia(ambiente: str, valor: str) -> None:
    if not valor:
        listar(ambiente, "")
        # Um arquivo arrastado para a janela chega entre aspas.
        valor = input("Nome da cópia, ou caminho completo do arquivo: ").strip(' "')
    if not valor:
        raise FalhaNaCopia("Nada foi alterado.")
    arquivo = Path(valor)
    if not arquivo.is_file():
        arquivo = pastas.pasta(ambiente) / arquivo.name
    if not arquivo.is_file():
        raise FalhaNaCopia("Não encontrei esse arquivo de cópia.")
    print("Os dados atuais serão trocados pelos da cópia. O banco atual fica guardado.")
    texto = input("Chave de recuperação (Enter usa a deste computador): ").strip()
    if input("Digite RESTAURAR para continuar: ").strip() != "RESTAURAR":
        raise FalhaNaCopia("Nada foi alterado.")
    usada = texto or pastas.ler_segredos(ambiente)["FIN_CHAVE_COPIAS"]
    antigo = restaurar.substituir(ambiente, arquivo, usada)
    print(f"Pronto. Os dados anteriores ficaram no banco {antigo}.")


def descartar(ambiente: str, _valor: str) -> None:
    antigos = restaurar.bancos_antigos(ambiente)
    print("Bancos antigos:", ", ".join(antigos) or "nenhum")
    if antigos and input("Digite APAGAR para excluir de vez: ").strip() == "APAGAR":
        restaurar.apagar_bancos_antigos(ambiente)
        print("Apagados.")


ACOES = {
    "agora": agora, "testar": testar, "listar": listar, "chave": chave, "destino": destino,
    "restaurar": restaurar_copia, "descartar": descartar,
    # Usadas pelo próprio sistema.
    "ao-abrir": lambda a, _: rotina.automatico(a, ao_abrir=True),
    "automatico": lambda a, _: rotina.automatico(a),
    "apagar-tudo": lambda a, _: rotina.apagar_tudo(a),
}  # fmt: skip


def main() -> None:
    acao, ambiente, valor, *_ = [*sys.argv[1:], "", "", ""]
    ambiente = ambiente or "real"
    if acao not in ACOES or ambiente not in banco.AMBIENTES:
        raise SystemExit(__doc__)
    banco.iniciar()
    try:
        ACOES[acao](ambiente, valor)
    except (FalhaNaCopia, CopiaInvalida) as erro:
        raise SystemExit(f"Não foi possível: {erro}") from None


if __name__ == "__main__":
    main()
