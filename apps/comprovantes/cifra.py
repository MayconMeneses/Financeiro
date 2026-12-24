"""Cifra dos arquivos. A chave fica fora do banco: uma cópia do banco não abre nenhum deles."""

import base64
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings


def _aes(chave: str = "") -> AESGCM:
    return AESGCM(base64.b64decode(chave or settings.CHAVE_COMPROVANTES))


def _vinculo(usuario_id: int, resumo: str) -> bytes:
    """Prende o conteúdo ao dono e ao arquivo: trocar linhas no banco é detectado."""
    return f"comprovante:{usuario_id}:{resumo}".encode()


def cifrar(dados: bytes, usuario_id: int, resumo: str) -> bytes:
    nonce = os.urandom(12)
    return nonce + _aes().encrypt(nonce, dados, _vinculo(usuario_id, resumo))


def decifrar(cifrado: bytes, usuario_id: int, resumo: str, chave: str = "") -> bytes:
    """`chave` só é informada ao conferir uma cópia de segurança, que traz a própria."""
    return _aes(chave).decrypt(cifrado[:12], cifrado[12:], _vinculo(usuario_id, resumo))
