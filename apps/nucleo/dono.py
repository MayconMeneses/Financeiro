"""Isolamento por usuário. Todo registro financeiro herda de RegistroDoUsuario."""

from django.conf import settings
from django.db import models
from django.shortcuts import get_object_or_404


class ConsultaDoUsuario(models.QuerySet):
    def do_usuario(self, usuario):
        return self.filter(usuario=usuario)


class RegistroDoUsuario(models.Model):
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)

    objects = ConsultaDoUsuario.as_manager()

    class Meta:
        abstract = True


def obter_do_usuario(modelo: type[models.Model], usuario, **filtros):
    """Registro de outra pessoa responde 404, como se não existisse."""
    return get_object_or_404(modelo._default_manager.filter(usuario=usuario), **filtros)
