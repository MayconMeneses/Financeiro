import hashlib
import re

from django.db import transaction
from django.db.models import Sum

from apps.auditoria.servicos import registrar
from apps.caixa.servicos import OperacaoInvalida
from apps.comprovantes.cifra import cifrar, decifrar
from apps.comprovantes.models import Comprovante, ComprovanteConteudo

TAMANHO_MAXIMO = 10 * 1024 * 1024
COTA = 200 * 1024 * 1024  # por conta: o disco é dividido entre todas
ASSINATURAS = {
    b"%PDF-": ("application/pdf", {"pdf"}),
    b"\xff\xd8\xff": ("image/jpeg", {"jpg", "jpeg"}),
    b"\x89PNG\r\n\x1a\n": ("image/png", {"png"}),
}


def identificar(nome: str, dados: bytes) -> str:
    """Confere o conteúdo real, não só a extensão."""
    extensao = nome.rsplit(".", 1)[-1].lower() if "." in nome else ""
    for assinatura, (tipo, extensoes) in ASSINATURAS.items():
        if dados.startswith(assinatura) and extensao in extensoes:
            return tipo
    raise OperacaoInvalida("Envie um arquivo PDF, JPG ou PNG válido.")


def limpar_nome(nome: str) -> str:
    base = re.split(r"[\\/]", nome)[-1]
    limpo = re.sub(r"[^\w .()-]", "_", base).strip(". ")
    return limpo[-120:] or "comprovante"


@transaction.atomic
def anexar(usuario, alvo: str, registro, nome: str, dados: bytes, ip: str):
    """Devolve o comprovante e outro igual já enviado, se houver."""
    if not dados or len(dados) > TAMANHO_MAXIMO:
        raise OperacaoInvalida("O arquivo precisa ter até 10 MB e não pode estar vazio.")
    tipo = identificar(nome, dados)
    resumo = hashlib.sha256(dados).hexdigest()
    iguais = Comprovante.objects.do_usuario(usuario).filter(resumo=resumo)
    if iguais.filter(**{alvo: registro}).exists():
        raise OperacaoInvalida("Este mesmo arquivo já está anexado aqui.")
    repetido = iguais.first()
    usado = Comprovante.objects.do_usuario(usuario).aggregate(soma=Sum("tamanho"))["soma"] or 0
    if usado + len(dados) > COTA:
        raise OperacaoInvalida(
            "Seus comprovantes chegaram a 200 MB. Remova algum para anexar outro."
        )
    comprovante = Comprovante.objects.create(
        usuario=usuario,
        nome=limpar_nome(nome),
        tipo=tipo,
        tamanho=len(dados),
        resumo=resumo,
        **{alvo: registro},
    )
    ComprovanteConteudo.objects.create(
        usuario=usuario, comprovante=comprovante, cifrado=cifrar(dados, usuario.pk, resumo)
    )
    registrar(
        "comprovante.anexado",
        usuario=usuario,
        objeto=comprovante,
        depois={"alvo": alvo, "registro": registro.pk, "tamanho": len(dados)},
        ip=ip,
    )
    return comprovante, repetido


def abrir(comprovante: Comprovante) -> bytes:
    cifrado = bytes(comprovante.conteudo.cifrado)
    return decifrar(cifrado, comprovante.usuario_id, comprovante.resumo)


@transaction.atomic
def remover(comprovante: Comprovante, ip: str) -> None:
    registrar(
        "comprovante.removido",
        usuario=comprovante.usuario,
        objeto=comprovante,
        antes={"nome": comprovante.nome, "tamanho": comprovante.tamanho},
        ip=ip,
    )
    comprovante.delete()
