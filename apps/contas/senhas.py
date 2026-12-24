from django.contrib.auth.hashers import Argon2PasswordHasher
from django.core.exceptions import ValidationError


class Argon2id(Argon2PasswordHasher):
    """Argon2id acima do mínimo da OWASP (19 MiB), sem pesar em máquina com pouca memória."""

    time_cost = 3
    memory_cost = 65_536
    parallelism = 1


class ValidadorTamanhoMaximo:
    """Evita que uma senha gigante consuma processamento."""

    MAXIMO = 128

    def validate(self, password, user=None):
        if len(password) > self.MAXIMO:
            raise ValidationError(f"Use no máximo {self.MAXIMO} caracteres.", code="senha_longa")

    def get_help_text(self):
        return f"Use no máximo {self.MAXIMO} caracteres."
