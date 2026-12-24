"""Arquivo de cópia cifrado em blocos com AES-256-GCM. Não depende do Django.

Formato: marca, sal, conferência da chave e blocos. Cada bloco leva o tamanho, um sinal de
"último" autenticado e o número na sequência: corte, troca de ordem ou alteração são detectados.
"""

import base64
import hmac
import secrets
from collections.abc import Iterator
from typing import BinaryIO

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

MARCA = b"FINCOPIA1\n"
BLOCO = 1024 * 1024
_SELO = 16


class CopiaInvalida(Exception):
    """A mensagem pode ser mostrada ao usuário."""


class ChaveErrada(CopiaInvalida):
    pass


def _bytes_da_chave(chave: str) -> bytes:
    limpa = "".join(c for c in chave.upper() if c.isalnum())
    try:
        dados = base64.b32decode(limpa)
    except ValueError:
        dados = b""
    if len(dados) != 20:
        raise ChaveErrada("A chave de recuperação deve ter 32 letras e números.")
    return dados


def _derivar(chave: str, sal: bytes) -> tuple[AESGCM, bytes]:
    """Uma chave por arquivo, para a sequência de blocos poder recomeçar do zero."""
    bruto = HKDF(SHA256(), 40, sal, b"financeiro:copia").derive(_bytes_da_chave(chave))
    return AESGCM(bruto[:32]), bruto[32:]


class Cifrador:
    def __init__(self, destino: BinaryIO, chave: str):
        sal = secrets.token_bytes(16)
        self._aes, conferencia = _derivar(chave, sal)
        self._destino, self._pendente, self._numero = destino, bytearray(), 0
        destino.write(MARCA + sal + conferencia)

    def escrever(self, dados: bytes) -> None:
        self._pendente += dados
        while len(self._pendente) > BLOCO:  # guarda sempre algo para o último bloco
            self._gravar(bytes(self._pendente[:BLOCO]), ultimo=False)
            del self._pendente[:BLOCO]

    def encerrar(self) -> None:
        """Só quem chama isto declara o conteúdo completo."""
        self._gravar(bytes(self._pendente), ultimo=True)

    def _gravar(self, dados: bytes, *, ultimo: bool) -> None:
        sinal = b"\x01" if ultimo else b"\x00"
        cifrado = self._aes.encrypt(self._numero.to_bytes(12, "big"), dados, sinal)
        self._destino.write(len(cifrado).to_bytes(4, "big") + sinal + cifrado)
        self._numero += 1


def decifrar(origem: BinaryIO, chave: str) -> Iterator[bytes]:
    """Entrega cada bloco já autenticado. Só é completo se o iterador terminar sem erro."""
    if origem.read(len(MARCA)) != MARCA:
        raise CopiaInvalida("Este arquivo não é uma cópia de segurança do sistema.")
    sal, conferencia = origem.read(16), origem.read(8)
    aes, esperada = _derivar(chave, sal)
    if not hmac.compare_digest(conferencia, esperada):
        raise ChaveErrada("A chave de recuperação não é a desta cópia.")
    numero, sinal = 0, b""
    while sinal != b"\x01":
        tamanho, sinal = int.from_bytes(origem.read(4), "big"), origem.read(1)
        if not _SELO <= tamanho <= BLOCO + _SELO:
            raise CopiaInvalida("A cópia está incompleta ou foi alterada.")
        try:
            yield aes.decrypt(numero.to_bytes(12, "big"), origem.read(tamanho), sinal)
        except InvalidTag as erro:
            raise CopiaInvalida("A cópia está incompleta ou foi alterada.") from erro
        numero += 1
    if origem.read(1):
        raise CopiaInvalida("A cópia tem conteúdo a mais e foi recusada.")
