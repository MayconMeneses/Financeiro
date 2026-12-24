"""Último recurso, para quem perdeu a senha e os códigos. Exige acesso a este computador."""

import getpass

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management import BaseCommand, CommandError

from apps.contas.models import Usuario, normalizar_email
from apps.contas.servicos import trocar_senha


class Command(BaseCommand):
    help = "Redefine a senha de um usuário e encerra todos os acessos."

    def add_arguments(self, parser):
        parser.add_argument("email")

    def handle(self, *args, **options):
        usuario = Usuario.objects.filter(email=normalizar_email(options["email"])).first()
        if usuario is None:
            raise CommandError("Usuário não encontrado neste ambiente.")
        senha = getpass.getpass("Nova senha: ")
        if senha != getpass.getpass("Repita a nova senha: "):
            raise CommandError("As senhas não são iguais. Nada foi alterado.")
        try:
            validate_password(senha, usuario)
        except ValidationError as erro:
            raise CommandError(" ".join(erro.messages)) from erro
        trocar_senha(usuario, senha, None, None)
        self.stdout.write("Senha alterada. Todos os acessos foram encerrados.")
