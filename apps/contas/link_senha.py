"""Link para criar outra senha, enviado por e-mail. Vale 30 minutos e uma única vez.

O link é assinado e depende da senha atual: trocar a senha ou entrar na conta o invalida.
Por isso nada precisa ser guardado no banco.
"""

import logging
import threading

from django.contrib.auth.tokens import default_token_generator
from django.core.mail import EmailMessage
from django.db import transaction
from django.urls import reverse

from apps.auditoria.servicos import registrar
from apps.contas import limites
from apps.contas.models import Sessao, Usuario, normalizar_email
from apps.nucleo.isolamento import como_usuario

registro = logging.getLogger(__name__)

TEXTO = """Olá, {nome}.

Recebemos um pedido para criar uma nova senha no Financeiro. Abra este endereço:

{link}

Ele vale por 30 minutos e funciona uma única vez.

Se você não fez este pedido, ignore a mensagem. Sua senha continua a mesma.
"""


class LinkInvalido(Exception):
    pass


def pedir(email: str, ip: str, absoluto) -> None:
    """Quem pede recebe sempre a mesma resposta: a tela não revela quais contas existem."""
    conta = normalizar_email(email)
    limites.reservar(f"link:{conta}", f"link:{ip}")
    usuario = Usuario.objects.filter(email=conta, is_active=True).first()
    registrar("conta.link_pedido", usuario=usuario, ip=ip)
    if usuario is None:
        return
    token = default_token_generator.make_token(usuario)
    link = absoluto(reverse("contas:nova_senha", args=[usuario.pk, token]))
    mensagem = EmailMessage(
        "Nova senha do Financeiro", TEXTO.format(nome=usuario.nome, link=link), to=[usuario.email]
    )
    # Fora do pedido: esperar o envio mostraria, pelo tempo, que a conta existe.
    threading.Thread(target=_enviar, args=[mensagem], daemon=True).start()


def _enviar(mensagem: EmailMessage) -> None:
    try:
        mensagem.send()
    except Exception as erro:  # o texto do erro pode trazer o endereço: só o tipo é registrado
        codigo = getattr(erro, "smtp_code", "")
        registro.error("E-mail não enviado: %s %s", type(erro).__name__, codigo)


def dono_do_link(pk: int, token: str, *, travar: bool = False) -> Usuario:
    contas = Usuario.objects.select_for_update() if travar else Usuario.objects
    usuario = contas.filter(pk=pk, is_active=True).first()
    if usuario is None or not default_token_generator.check_token(usuario, token):
        raise LinkInvalido
    return usuario


def trocar(pk: int, token: str, nova_senha: str, ip: str) -> None:
    with transaction.atomic(), como_usuario(pk):
        usuario = dono_do_link(pk, token, travar=True)  # dois usos ao mesmo tempo: só um vale
        usuario.set_password(nova_senha)
        usuario.save(update_fields=["password"])
        encerradas, _ = Sessao.objects.filter(usuario=usuario).delete()
        registrar(
            "conta.senha_recuperada_email",
            usuario=usuario,
            objeto=usuario,
            depois={"acessos_encerrados": encerradas},
            ip=ip,
        )
    limites.liberar(usuario.email, ip)
