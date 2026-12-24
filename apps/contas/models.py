from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models

from apps.nucleo.dono import RegistroDoUsuario


class GerenteDeUsuarios(BaseUserManager["Usuario"]):
    def get_by_natural_key(self, username):
        return self.get(email=normalizar_email(username))

    def criar(self, email: str, nome: str, senha: str, *, administrador: bool = False) -> Usuario:
        usuario = self.model(
            email=normalizar_email(email), nome=nome.strip(), administrador=administrador
        )
        usuario.set_password(senha)
        usuario.save(using=self._db)
        return usuario


def normalizar_email(email: str) -> str:
    return email.strip().lower()


class Usuario(AbstractBaseUser):
    email = models.EmailField("e-mail", unique=True)
    nome = models.CharField(max_length=80)
    is_active = models.BooleanField(default=True)
    # Convida pessoas e cuida das cópias. Não dá acesso aos lançamentos de ninguém.
    administrador = models.BooleanField(default=False)
    criado_em = models.DateTimeField(auto_now_add=True)

    objects = GerenteDeUsuarios()
    USERNAME_FIELD = "email"

    class Meta:
        db_table = "usuario"

    def __str__(self) -> str:
        return self.nome


class Sessao(models.Model):
    """Guarda só o hash da chave: quem ler o banco não consegue usar a sessão."""

    chave_hash = models.CharField(max_length=64, unique=True)
    usuario = models.ForeignKey(Usuario, null=True, on_delete=models.CASCADE)
    dados = models.TextField()
    navegador = models.CharField(max_length=60, blank=True)
    criada_em = models.DateTimeField(auto_now_add=True)
    ultima_atividade = models.DateTimeField()
    expira_em = models.DateTimeField(db_index=True)

    class Meta:
        db_table = "sessao"
        ordering = ["-ultima_atividade"]


class CodigoRecuperacao(RegistroDoUsuario):
    codigo_hash = models.CharField(max_length=64)
    usado_em = models.DateTimeField(null=True)

    class Meta:
        db_table = "codigo_recuperacao"
        constraints = [
            models.UniqueConstraint(fields=["usuario", "codigo_hash"], name="codigo_unico")
        ]


class Convite(models.Model):
    """Permite criar uma conta. Consultado antes de existir acesso: por isso não tem dono."""

    codigo_hash = models.CharField(max_length=64, unique=True)
    para = models.CharField(max_length=80)
    criado_em = models.DateTimeField(auto_now_add=True)
    expira_em = models.DateTimeField()
    usado_em = models.DateTimeField(null=True)

    class Meta:
        db_table = "convite"
        ordering = ["-id"]


class LimiteTentativa(models.Model):
    """Contador por conta ou endereço. A chave é um HMAC, não o e-mail ou IP."""

    chave = models.CharField(max_length=64, unique=True)
    falhas = models.PositiveIntegerField(default=0)
    ultima_falha = models.DateTimeField()
    bloqueado_ate = models.DateTimeField(null=True)

    class Meta:
        db_table = "limite_tentativa"
