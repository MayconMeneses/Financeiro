"""Tudo o que a conta guarda, em um ZIP gerado aos poucos: nada aberto fica no disco."""

import base64
import csv
import io
import json
import zipfile
from collections.abc import Iterator
from datetime import date, datetime

from django.apps import apps
from django.db import connection, models, transaction
from django.utils import timezone

from apps.comprovantes.models import Comprovante
from apps.comprovantes.servicos import abrir
from apps.contas.models import Usuario
from apps.nucleo.isolamento import como_usuario
from apps.relatorios.exportar.texto import neutralizar

# Só controle interno e segredos de acesso. Um teste cobra a decisão para cada tabela nova.
FORA = {
    "sessao": "chaves de acesso",
    "convite": "controle de quem pode criar conta",
    "codigo_recuperacao": "códigos em formato irreversível",
    "ligacao_central": "chave de acesso ao painel central",
    "pedido_central": "controle contra pedido repetido",
    "limite_tentativa": "contador sem identificação",
    "chave_operacao": "controle contra envio repetido",
    "comprovante_conteudo": "vai como arquivo na pasta comprovantes",
}
NUNCA = {"password"}
SEM_VALOR = {("linha_importacao", "alvo"), ("linha_importacao", "registro")}
TIPOS = {"pdf": "pdf", "jpg": "jpg", "jpeg": "jpg", "png": "png"}
LEIA = """Seus dados do Financeiro, exportados em {quando:%d/%m/%Y às %H:%M}.

planilhas/     uma planilha CSV por assunto; abre no Excel, com valores em reais
dados.json     os mesmos dados para outros programas, com valores em centavos
comprovantes/  os arquivos anexados; o número no início do nome é o "id" em comprovante.csv

Este arquivo não tem senha. Guarde em lugar seguro.
Senha, códigos de recuperação e chaves de acesso não são incluídos.
"""


def modelos() -> list[type[models.Model]]:
    nossos = [c for c in apps.get_app_configs() if c.name.startswith("apps.")]
    todos = [m for c in nossos for m in c.get_models()]
    return [m for m in todos if m._meta.db_table not in FORA]


def _campos(modelo) -> list[models.Field]:
    return [c for c in modelo._meta.concrete_fields if c.name not in NUNCA]


def _registros(modelo, usuario) -> Iterator[list]:
    filtro = {"pk": usuario.pk} if modelo is Usuario else {"usuario": usuario}
    nomes = [c.attname for c in _campos(modelo)]
    consulta = modelo._default_manager.filter(**filtro).order_by("pk")
    yield from consulta.values_list(*nomes).iterator(chunk_size=500)


def em_dinheiro(modelo, campo: models.Field) -> bool:
    """Todo dinheiro é gravado em centavos em um inteiro grande."""
    return (
        isinstance(campo, models.BigIntegerField)
        and not campo.primary_key
        and (modelo._meta.db_table, campo.name) not in SEM_VALOR
    )


def _na_planilha(valor, dinheiro: bool) -> str:
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return "sim" if valor else "não"
    if dinheiro:
        return f"{'-' if valor < 0 else ''}{abs(valor) // 100},{abs(valor) % 100:02d}"
    if isinstance(valor, datetime):
        return f"{timezone.localtime(valor):%d/%m/%Y %H:%M:%S}"
    if isinstance(valor, date):
        return f"{valor:%d/%m/%Y}"
    if isinstance(valor, int):
        return str(valor)
    texto = valor if isinstance(valor, str) else json.dumps(valor, ensure_ascii=False)
    return neutralizar(texto)


def _no_json(valor):
    if isinstance(valor, (datetime, date)):
        return valor.isoformat()
    if isinstance(valor, (bytes, memoryview)):
        return base64.b64encode(bytes(valor)).decode()
    return str(valor)


class _Saida(io.RawIOBase):
    """Recebe o que o ZIP escreve e entrega em pedaços."""

    def __init__(self) -> None:
        self._partes: list[bytes] = []

    def writable(self) -> bool:
        return True

    def write(self, dados) -> int:
        self._partes.append(bytes(dados))
        return len(dados)

    def retirar(self) -> bytes:
        dados = b"".join(self._partes)
        self._partes.clear()
        return dados


def gerar(usuario) -> Iterator[bytes]:
    """Se algo falhar no meio, o ZIP fica sem o índice final e não abre como completo."""
    saida = _Saida()
    ja_aberta = connection.in_atomic_block
    with (
        transaction.atomic(),
        zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as pacote,  # type: ignore[arg-type]
    ):
        if not ja_aberta:  # tudo do mesmo instante, mesmo que você continue usando o sistema
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        # O envio acontece depois que o pedido terminou: a conta precisa ser dita de novo.
        with como_usuario(usuario.pk):
            yield from _conteudo(usuario, pacote, saida)
    yield saida.retirar()


def _conteudo(usuario, pacote, saida) -> Iterator[bytes]:
    pacote.writestr("LEIA-ME.txt", LEIA.format(quando=timezone.localtime()))
    for modelo in modelos():
        nome = f"planilhas/{modelo._meta.db_table}.csv"
        with pacote.open(nome, "w") as arquivo:
            _planilha(modelo, usuario, arquivo)
        yield saida.retirar()
    with pacote.open("dados.json", "w") as arquivo:
        _json(usuario, arquivo)
    yield saida.retirar()
    comprovantes = Comprovante.objects.do_usuario(usuario).order_by("pk")
    for comprovante in comprovantes.iterator(chunk_size=20):
        tipo = TIPOS.get(comprovante.tipo.rsplit("/", 1)[-1].lower(), "bin")
        pacote.writestr(f"comprovantes/{comprovante.pk}.{tipo}", abrir(comprovante))
        yield saida.retirar()


def _planilha(modelo, usuario, arquivo) -> None:
    texto = io.TextIOWrapper(arquivo, encoding="utf-8-sig", newline="")
    escritor = csv.writer(texto, delimiter=";", lineterminator="\r\n")
    campos = _campos(modelo)
    dinheiro = [em_dinheiro(modelo, c) for c in campos]
    escritor.writerow([c.attname for c in campos])
    for linha in _registros(modelo, usuario):
        escritor.writerow([_na_planilha(v, d) for v, d in zip(linha, dinheiro, strict=True)])
    texto.flush()
    texto.detach()


def _json(usuario, arquivo) -> None:
    arquivo.write(b"{")
    for n, modelo in enumerate(modelos()):
        nomes = [c.attname for c in _campos(modelo)]
        arquivo.write((",\n" if n else "\n").encode() + f'"{modelo._meta.db_table}": ['.encode())
        for i, linha in enumerate(_registros(modelo, usuario)):
            registro = dict(zip(nomes, linha, strict=True))
            texto = json.dumps(registro, ensure_ascii=False, default=_no_json)
            arquivo.write((",\n" if i else "\n").encode() + texto.encode())
        arquivo.write(b"]")
    arquivo.write(b"\n}\n")
