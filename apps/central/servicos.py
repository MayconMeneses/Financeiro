"""Cadastro vindo do painel central, ativação da conta e situação do plano."""

import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from apps.assinaturas.mercadopago import Indisponivel
from apps.auditoria.servicos import registrar
from apps.central import painel
from apps.central.models import LigacaoCentral, SituacaoCentral
from apps.contas.models import Usuario
from apps.contas.servicos import TRAVA_DE_CADASTRO, EmailEmUso, criar_com_codigos
from apps.nucleo.isolamento import como_usuario
from apps.privacidade.servicos import excluir_conta

VALIDADE = timedelta(hours=72)


class AtivacaoInvalida(Exception):
    pass


class ContaProtegida(Exception):
    """Quem administra só exclui a própria conta por aqui, com a senha."""


def _resumo(codigo: str) -> str:
    return hashlib.sha256(codigo.encode()).hexdigest()


def _travar_cadastros() -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [TRAVA_DE_CADASTRO])


def _email_ocupado(email: str, cliente: int) -> bool:
    outras = LigacaoCentral.objects.filter(email=email, conta=None).exclude(cliente=cliente)
    return Usuario.objects.filter(email=email).exists() or outras.exists()


@transaction.atomic
def cadastrar(cliente: int, nome: str, email: str, chave: str):
    """Devolve a ligação, o código de ativação e se ela é nova. Repetir não duplica nada.

    Com a conta já criada, só a chave muda: o acesso da pessoa não é tocado.
    """
    _travar_cadastros()
    ligacao = LigacaoCentral.objects.filter(cliente=cliente).first()
    nova = ligacao is None
    ligacao = ligacao or LigacaoCentral(cliente=cliente)
    ligacao.chave_cifrada = painel.guardar_chave(chave, cliente)
    codigo = None
    if ligacao.conta_id is None:
        if _email_ocupado(email, cliente):
            raise EmailEmUso
        codigo = secrets.token_urlsafe(32)
        ligacao.nome, ligacao.email = nome, email
        ligacao.ativacao_hash = _resumo(codigo)
        ligacao.ativacao_ate = timezone.now() + VALIDADE
    ligacao.save()
    registrar("central.cadastro", depois={"cliente": cliente, "nova": nova})
    return ligacao, codigo, nova


def a_ativar(codigo: str) -> LigacaoCentral:
    ligacao = LigacaoCentral.objects.filter(
        ativacao_hash=_resumo(codigo), ativacao_ate__gt=timezone.now(), conta=None
    ).first()
    if ligacao is None:
        raise AtivacaoInvalida
    return ligacao


@transaction.atomic
def ativar(codigo: str, nome: str, senha: str, ip: str):
    _travar_cadastros()  # dois usos ao mesmo tempo: só um vale
    ligacao = a_ativar(codigo)
    if Usuario.objects.filter(email=ligacao.email).exists():
        raise EmailEmUso
    usuario, codigos = criar_com_codigos(ligacao.email, nome, senha, ip)
    ligacao.conta, ligacao.ativacao_hash, ligacao.ativacao_ate = usuario, None, None
    ligacao.save()
    return usuario, codigos


@transaction.atomic
def excluir(cliente: int) -> bool:
    """Apaga a conta ou o convite do cliente. A cobrança já foi encerrada pelo painel."""
    _travar_cadastros()  # uma ativação ao mesmo tempo espera, e o link já não vale
    ligacao = LigacaoCentral.objects.select_related("conta").filter(cliente=cliente).first()
    if ligacao is None:
        return False
    if ligacao.conta is None:
        ligacao.delete()
    elif ligacao.conta.administrador:
        raise ContaProtegida
    else:
        excluir_conta(ligacao.conta)
    registrar("central.exclusao", depois={"cliente": cliente})
    return True


def ligacao_de(usuario) -> LigacaoCentral | None:
    return LigacaoCentral.objects.filter(conta=usuario).first()


def situacao_de(usuario) -> SituacaoCentral | None:
    return SituacaoCentral.objects.filter(usuario=usuario).first()


def atualizar(ligacao: LigacaoCentral) -> None:
    """Se o painel central não responder, vale a última situação recebida."""
    conta = ligacao.conta_id
    if conta is None:
        return  # ainda não ativou
    dados = painel.resumo(ligacao)  # fora de transação: não segura o banco durante a espera
    with como_usuario(conta):
        SituacaoCentral.objects.update_or_create(
            usuario_id=conta, defaults=dados | {"recebida_em": timezone.now()}
        )


def encerrar_cobranca(usuario) -> None:
    ligacao = ligacao_de(usuario)
    if ligacao is None:
        return
    if not settings.CENTRAL_LIGADA:
        raise Indisponivel("painel central desligado")
    painel.encerrar(ligacao)
