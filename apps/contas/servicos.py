"""Casos de uso de conta e acesso. Cada operação e sua auditoria são gravadas juntas."""

import base64
import secrets

from django.contrib.auth import authenticate
from django.db import connection, transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from apps.auditoria.servicos import registrar
from apps.contas import convites, limites
from apps.contas.models import CodigoRecuperacao, Sessao, Usuario, normalizar_email
from apps.contas.sessoes import ativas, hash_da_chave
from apps.nucleo.isolamento import como_usuario

QUANTIDADE_DE_CODIGOS = 8
TRAVA_DE_CADASTRO = 5_434_001


class CadastroFechado(Exception):
    pass


class EmailEmUso(Exception):
    pass


class CredenciaisInvalidas(Exception):
    pass


def cadastro_aberto() -> bool:
    """Sem nenhuma conta, a primeira dispensa convite e passa a administrar o sistema."""
    return not Usuario.objects.exists()


def _hash_codigo(codigo: str) -> str:
    limpo = codigo.upper().replace("-", "").replace(" ", "")
    return salted_hmac("recuperacao", limpo, algorithm="sha256").hexdigest()


def _novos_codigos(usuario: Usuario) -> list[str]:
    """Substitui todos os códigos. O texto só existe nesta resposta."""
    CodigoRecuperacao.objects.do_usuario(usuario).delete()
    codigos = []
    for _ in range(QUANTIDADE_DE_CODIGOS):
        bruto = base64.b32encode(secrets.token_bytes(10)).decode()  # 80 bits
        codigos.append("-".join(bruto[i : i + 4] for i in range(0, 16, 4)))
    CodigoRecuperacao.objects.bulk_create(
        CodigoRecuperacao(usuario=usuario, codigo_hash=_hash_codigo(c)) for c in codigos
    )
    return codigos


@transaction.atomic
def cadastrar(email: str, nome: str, senha: str, ip: str, convite: str = ""):
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [TRAVA_DE_CADASTRO])
    primeiro = cadastro_aberto()
    if not primeiro and not convites.usar(convite):
        raise CadastroFechado
    if Usuario.objects.filter(email=normalizar_email(email)).exists():
        raise EmailEmUso  # desfaz também o uso do convite
    return criar_com_codigos(email, nome, senha, ip, administrador=primeiro)


def criar_com_codigos(email: str, nome: str, senha: str, ip: str, *, administrador: bool = False):
    """Quem chama já conferiu a permissão e o e-mail, dentro da mesma transação."""
    usuario = Usuario.objects.criar(email, nome, senha, administrador=administrador)
    with como_usuario(usuario.pk):
        codigos = _novos_codigos(usuario)
        registrar("conta.criada", usuario=usuario, objeto=usuario, ip=ip)
    return usuario, codigos


@transaction.atomic
def _registrar_falha(operacao: str, conta: str, ip: str, iniciou_espera: bool) -> None:
    usuario = Usuario.objects.filter(email=conta).first()
    registrar(operacao, usuario=usuario, ip=ip)
    if iniciou_espera:
        registrar("acesso.bloqueado", usuario=usuario, ip=ip)


def verificar_acesso(request, email: str, senha: str, ip: str) -> Usuario:
    conta = normalizar_email(email)
    iniciou_espera = limites.reservar(conta, ip)
    usuario = authenticate(request, username=conta, password=senha)
    if usuario is None:
        _registrar_falha("acesso.falhou", conta, ip, iniciou_espera)
        raise CredenciaisInvalidas
    limites.liberar(conta, ip)
    registrar("acesso.entrou", usuario=usuario, ip=ip)
    return usuario


def recuperar_senha(email: str, codigo: str, nova_senha: str, ip: str) -> None:
    conta = normalizar_email(email)
    iniciou_espera = limites.reservar(conta, ip)
    usuario = Usuario.objects.filter(email=conta).first()
    if usuario is None or not _trocar_com_codigo(usuario, codigo, nova_senha, ip):
        _registrar_falha("conta.recuperacao_falhou", conta, ip, iniciou_espera)
        raise CredenciaisInvalidas
    limites.liberar(conta, ip)


def _trocar_com_codigo(usuario: Usuario, codigo: str, nova_senha: str, ip: str) -> bool:
    with como_usuario(usuario.pk), transaction.atomic():
        registro = (
            CodigoRecuperacao.objects.select_for_update()
            .filter(usuario=usuario, codigo_hash=_hash_codigo(codigo), usado_em=None)
            .first()
        )
        if registro is None:
            return False
        registro.usado_em = timezone.now()
        registro.save(update_fields=["usado_em"])
        _definir_senha(usuario, nova_senha)
        encerradas, _ = Sessao.objects.filter(usuario=usuario).delete()
        registrar(
            "conta.senha_recuperada",
            usuario=usuario,
            objeto=usuario,
            depois={"acessos_encerrados": encerradas},
            ip=ip,
        )
    return True


def _definir_senha(usuario: Usuario, nova_senha: str) -> None:
    usuario.set_password(nova_senha)
    usuario.save(update_fields=["password"])


@transaction.atomic
def trocar_senha(usuario: Usuario, nova_senha: str, chave_atual: str | None, ip: str | None):
    _definir_senha(usuario, nova_senha)
    encerradas = encerrar_outras(usuario, chave_atual)
    registrar(
        "conta.senha_alterada",
        usuario=usuario,
        objeto=usuario,
        depois={"acessos_encerrados": encerradas},
        ip=ip,
    )


@transaction.atomic
def gerar_codigos(usuario: Usuario, ip: str) -> list[str]:
    codigos = _novos_codigos(usuario)
    registrar("conta.recuperacao_renovada", usuario=usuario, objeto=usuario, ip=ip)
    return codigos


def acessos_ativos(usuario: Usuario, chave_atual: str | None) -> list[Sessao]:
    acessos = list(ativas().filter(usuario=usuario))
    atual = hash_da_chave(chave_atual or "")
    for acesso in acessos:
        acesso.atual = acesso.chave_hash == atual
    return acessos


def encerrar_outras(usuario: Usuario, chave_atual: str | None) -> int:
    outras = Sessao.objects.filter(usuario=usuario)
    if chave_atual:
        outras = outras.exclude(chave_hash=hash_da_chave(chave_atual))
    return outras.delete()[0]


@transaction.atomic
def encerrar_acesso(usuario: Usuario, sessao: Sessao, ip: str) -> None:
    registrar("acesso.encerrado", usuario=usuario, objeto=sessao, ip=ip)
    sessao.delete()


@transaction.atomic
def mudar_bloqueio(administrador: Usuario, alvo: Usuario, bloquear: bool, ip: str) -> None:
    """Bloquear corta o acesso na hora e não apaga nada. O acesso volta com a mesma senha."""
    alvo.is_active = not bloquear
    alvo.save(update_fields=["is_active"])
    Sessao.objects.filter(usuario=alvo).delete()
    operacao = "acesso.conta_bloqueada" if bloquear else "acesso.conta_reativada"
    registrar(operacao, usuario=administrador, objeto=alvo, ip=ip)
    registrar(operacao, usuario=alvo, objeto=alvo)
