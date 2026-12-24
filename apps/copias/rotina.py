"""O que acontece sozinho enquanto o sistema está aberto: copiar, enviar para fora e testar."""

from datetime import datetime, timedelta
from pathlib import Path

from apps.copias import gerar, pastas, restaurar
from apps.copias.envelope import CopiaInvalida

INTERVALO = timedelta(hours=1)
INTERVALO_DO_TESTE = timedelta(days=7)


def retencao(ambiente: str) -> tuple[int, int]:
    segredos = pastas.ler_segredos(ambiente)
    return int(segredos.get("FIN_COPIAS_DIAS", 14)), int(segredos.get("FIN_COPIAS_MESES", 6))


def copiar(ambiente: str) -> pastas.Copia:
    """Cópia completa do percurso: fazer, repetir fora e apagar as vencidas."""
    copia = gerar.fazer(ambiente)
    dias, meses = retencao(ambiente)
    gerar.enviar_para_fora(ambiente, copia, dias, meses)
    pastas.limpar(ambiente, pastas.pasta(ambiente), dias, meses)
    return copia


def _precisa(ambiente: str, *, ao_abrir: bool) -> bool:
    """Só copia se algo mudou. Ao abrir, não espera: cobre o que ficou da última vez."""
    nome = pastas.ler_segredos(ambiente)["FIN_BANCO_NOME"]
    with gerar.conectar(ambiente, nome) as conexao:
        linha = conexao.execute("SELECT EXISTS (SELECT 1 FROM usuario)").fetchone()
        evento = gerar.ultimo_evento(conexao)
    if not (linha and linha[0]):
        return False
    ultima = pastas.ler_estado(ambiente).get("ultima")
    if not ultima or not pastas.listar(ambiente):
        return True
    if ultima["evento"] == evento:
        return False
    return ao_abrir or datetime.fromisoformat(ultima["quando"]) + INTERVALO < datetime.now()


def automatico(ambiente: str, *, ao_abrir: bool = False) -> None:
    """Nunca interrompe o sistema: a falha fica anotada e aparece na tela."""
    try:
        if _precisa(ambiente, ao_abrir=ao_abrir):
            copiar(ambiente)
        if pastas.listar(ambiente) and restaurar.teste_vencido(ambiente, INTERVALO_DO_TESTE):
            restaurar.testar(ambiente)
    except (gerar.FalhaNaCopia, CopiaInvalida) as erro:
        _anotar_falha(ambiente, str(erro))
    except Exception, SystemExit:
        _anotar_falha(ambiente, "A cópia automática falhou por um erro inesperado.")
        raise


def _anotar_falha(ambiente: str, texto: str) -> None:
    agora = datetime.now().isoformat(timespec="seconds")
    pastas.anotar(ambiente, erro={"quando": agora, "texto": texto})


def apagar_tudo(ambiente: str) -> None:
    """Usada ao excluir a conta: cópias daqui, do destino de fora e bancos antigos."""
    destino = pastas.ler_segredos(ambiente).get("FIN_COPIAS_DESTINO")
    nome = pastas.ler_segredos(ambiente)["FIN_BANCO_NOME"]
    with gerar.conectar(ambiente, nome) as conexao:
        # Espera uma cópia em andamento: senão ela surgiria depois de tudo apagado.
        conexao.execute("SELECT pg_advisory_xact_lock(%s)", [gerar.TRAVA])
        _apagar_arquivos(ambiente, destino)
    restaurar.apagar_bancos_antigos(ambiente)
    pastas.anotar(ambiente, ultima=None, teste=None, fora=None, erro=None, fora_erro=None)
    if destino and not Path(destino).is_dir():
        raise gerar.FalhaNaCopia(
            f"As cópias em {destino} continuam lá, porque o destino não está conectado."
        )


def _apagar_arquivos(ambiente: str, destino: str | None) -> None:
    for onde in (pastas.pasta(ambiente), Path(destino) if destino else None):
        for copia in pastas.listar(ambiente, onde) if onde else ():
            copia.caminho.unlink()
