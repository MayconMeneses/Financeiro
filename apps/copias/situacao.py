"""O que a tela mostra sobre as cópias."""

from datetime import datetime, timedelta

from django.db import connection

from apps.contas.models import Usuario
from apps.copias import pastas
from config.ambiente import AMBIENTE

ATRASO = timedelta(hours=6)
AUTOMATICOS = ("real", "demo")  # os que scripts/servir.py copia sozinho


def responsavel(usuario) -> bool:
    """A cópia tem o banco inteiro: só quem administra o sistema mexe nela."""
    return usuario.administrador


def chave_na_tela() -> bool:
    """A chave abre os dados de todos. Com mais de uma conta, ela só sai pelo terminal."""
    return Usuario.objects.count() == 1


def _data(registro: dict | None) -> datetime | None:
    return datetime.fromisoformat(registro["quando"]) if registro else None


def situacao() -> dict:
    estado = pastas.ler_estado(AMBIENTE)
    copias = pastas.listar(AMBIENTE)
    return {
        "copias": copias,
        "ultima": copias[0] if copias else None,
        "automatica": AMBIENTE in AUTOMATICOS,
        "teste": estado.get("teste"),
        "testada_em": _data(estado.get("teste")),
        "fora_em": _data(estado.get("fora")),
        "baixada_em": _data(estado.get("baixada")),
        "chave_na_tela": chave_na_tela(),
        "chave_vista": bool(estado.get("chave_vista")),
        "erros": [e["texto"] for e in (estado.get("erro"), estado.get("fora_erro")) if e],
    }


def _atrasada(ultima: dict | None) -> bool:
    """Pega também o caso em que a rotina nem conseguiu começar e não anotou a falha."""
    if not ultima:
        return True
    if datetime.fromisoformat(ultima["quando"]) + ATRASO > datetime.now():
        return False
    with connection.cursor() as cursor:
        cursor.execute("SELECT ultimo_evento()")
        return cursor.fetchone()[0] > ultima["evento"]


def aviso(usuario) -> str:
    """Texto do alerta, ou vazio quando está tudo em dia."""
    if AMBIENTE not in AUTOMATICOS or not responsavel(usuario):
        return ""
    estado = pastas.ler_estado(AMBIENTE)
    if erro := estado.get("erro") or estado.get("fora_erro"):
        return erro["texto"]
    if (teste := estado.get("teste")) and not teste["ok"]:
        return "O último teste de restauração da cópia de segurança falhou."
    copias = pastas.listar(AMBIENTE)
    if not copias:
        return "Ainda não há cópia de segurança dos seus dados."
    if _atrasada(estado.get("ultima")):
        return "A cópia de segurança está atrasada: há mudanças sem cópia há mais de 6 horas."
    if not estado.get("chave_vista"):
        return "Guarde a chave de recuperação fora deste computador."
    return ""
