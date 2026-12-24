"""Sessões no banco, com chave em hash, dono identificado e limite de inatividade."""

import hashlib
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import SESSION_KEY
from django.contrib.sessions.backends.base import CreateError, SessionBase, UpdateError
from django.db import IntegrityError, transaction
from django.utils import timezone

# Evita uma gravação a cada clique.
INTERVALO_DE_ATIVIDADE = timedelta(seconds=60)


def hash_da_chave(chave: str) -> str:
    return hashlib.sha256(chave.encode()).hexdigest()


def _modelo():
    from apps.contas.models import Sessao

    return Sessao


def ativas():
    agora = timezone.now()
    return _modelo().objects.filter(
        expira_em__gt=agora, ultima_atividade__gt=agora - settings.SESSAO_INATIVIDADE
    )


class SessionStore(SessionBase):
    def _registro(self, chave: str):
        return ativas().filter(chave_hash=hash_da_chave(chave))

    def load(self):
        registro = self._registro(self.session_key).first() if self.session_key else None
        if registro is None:
            self._session_key = None
            return {}
        agora = timezone.now()
        if agora - registro.ultima_atividade > INTERVALO_DE_ATIVIDADE:
            _modelo().objects.filter(pk=registro.pk).update(ultima_atividade=agora)
        return self.decode(registro.dados)

    def exists(self, session_key):
        return _modelo().objects.filter(chave_hash=hash_da_chave(session_key)).exists()

    def create(self):
        while True:
            self._session_key = self._get_new_session_key()
            try:
                self.save(must_create=True)
            except CreateError:
                continue
            self.modified = True
            return

    def save(self, must_create=False):
        if self.session_key is None:
            return self.create()
        dados = self._get_session(no_load=must_create)
        campos = {
            "usuario_id": dados.get(SESSION_KEY),
            "navegador": dados.get("navegador", ""),
            "dados": self.encode(dados),
            "ultima_atividade": timezone.now(),
        }
        resumo = hash_da_chave(self.session_key)
        if must_create:
            expira = timezone.now() + timedelta(seconds=settings.SESSION_COOKIE_AGE)
            try:
                with transaction.atomic():
                    _modelo().objects.create(chave_hash=resumo, expira_em=expira, **campos)
            except IntegrityError as erro:
                raise CreateError from erro
        # Uma sessão encerrada em outro aparelho não pode ser recriada por esta gravação.
        elif not _modelo().objects.filter(chave_hash=resumo).update(**campos):
            raise UpdateError

    def delete(self, session_key=None):
        chave = session_key or self.session_key
        if chave:
            _modelo().objects.filter(chave_hash=hash_da_chave(chave)).delete()

    @classmethod
    def clear_expired(cls):
        agora = timezone.now()
        _modelo().objects.filter(expira_em__lte=agora).delete()
        limite = agora - settings.SESSAO_INATIVIDADE
        _modelo().objects.filter(ultima_atividade__lte=limite).delete()
