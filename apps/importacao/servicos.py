"""Do arquivo à confirmação. Nenhum lançamento existe antes de `confirmar`."""

import hashlib
import re

from django import forms
from django.db import transaction
from django.utils import timezone

from apps.auditoria.servicos import registrar
from apps.caixa.models import Configuracao
from apps.caixa.servicos import OperacaoInvalida, OperacaoRepetida
from apps.comprovantes.servicos import limpar_nome
from apps.importacao import repetidas
from apps.importacao.destinos import gravar, motivo_da_recusa
from apps.importacao.interpretar import ler_data, ler_valor
from apps.importacao.leitura import ler
from apps.importacao.models import LinhaImportacao, LoteImportacao
from apps.importacao.sigilo import ocultar_cartoes
from apps.importacao.sugestoes import sugerir_destinos

Estado, Destino = LoteImportacao.Estado, LinhaImportacao.Destino
PENDENTES = 10
BLOCO = 50  # blocos maiores ficam mais lentos, não mais rápidos
SEM_ANO = re.compile(r"\d{1,2}[/.\-]\d{1,2}")
LIDOS = (
    "data", "valor", "descricao", "forma", "categoria", "destino", "alvo", "impressao",
    "repetida", "aviso", "erro",
)  # fmt: skip


def receber(usuario, nome: str, dados: bytes, cartao, ip: str) -> tuple[LoteImportacao, bool]:
    """Lê o arquivo para a área de espera. Devolve o lote e se ele já estava pendente."""
    resumo = hashlib.sha256(dados).hexdigest()
    pendentes = LoteImportacao.objects.do_usuario(usuario).exclude(estado=Estado.IMPORTADO)
    if igual := pendentes.filter(resumo=resumo, cartao=cartao).first():
        return igual, True
    if pendentes.count() >= PENDENTES:
        raise OperacaoInvalida("Há importações demais em espera. Termine ou descarte alguma.")
    formato, linhas, aviso = ler(nome, dados)
    with transaction.atomic():
        lote = LoteImportacao.objects.create(
            usuario=usuario, nome=ocultar_cartoes(limpar_nome(nome))[:120], formato=formato,
            resumo=resumo, cartao=cartao, aviso=aviso[:300],
        )  # fmt: skip
        LinhaImportacao.objects.bulk_create(
            LinhaImportacao(
                usuario=usuario, lote=lote, numero=n, celulas=[ocultar_cartoes(c) for c in linha]
            )
            for n, linha in enumerate(linhas, 1)
        )
        depois = {"formato": formato, "linhas": len(linhas)}
        registrar("importacao.enviada", usuario=usuario, objeto=lote, depois=depois, ip=ip)
    return lote, False


def travar(usuario, pk: int) -> LoteImportacao:
    lote = LoteImportacao.objects.select_for_update().get(usuario=usuario, pk=pk)
    if lote.estado == Estado.IMPORTADO:
        raise OperacaoInvalida("Esta importação já foi concluída. Nada foi duplicado.")
    return lote


def do_corpo(lote: LoteImportacao):
    """As linhas depois do cabeçalho."""
    return lote.linhas.filter(numero__gt=lote.mapa.get("cabecalho", 0))


def _interpretar(linha: LinhaImportacao, mapa: dict) -> None:
    def celula(campo: str) -> str:
        coluna = mapa.get(campo)
        return linha.celulas[coluna] if coluna is not None else ""

    linha.data, linha.valor, linha.erro, linha.aviso = None, None, "", ""
    linha.descricao = (celula("descricao") or "Sem descrição")[:120]
    try:
        linha.data = ler_data(celula("data"), mapa["ordem"], mapa.get("ano"))
        if mapa.get("valor") is not None:
            valor = ler_valor(celula("valor"), mapa["decimal"])
            linha.valor = -valor if mapa["sinal"] == "positivo" else valor
        else:
            lidos = {
                campo: abs(ler_valor(celula(campo), mapa["decimal"])) if celula(campo) else 0
                for campo in ("entrada", "saida")
            }
            linha.valor = lidos["entrada"] - lidos["saida"]
        if not linha.valor:
            linha.erro = "A linha não tem valor."
    except ValueError as erro:
        linha.erro = str(erro)


def _virar_o_ano(linhas: list[LinhaImportacao], mapa: dict) -> None:
    """Datas sem ano que vão de um dezembro a um janeiro não são do mesmo ano."""
    sem_ano = [i for i in linhas if i.data and SEM_ANO.fullmatch(i.celulas[mapa["data"]].strip())]
    meses = {i.data.month for i in sem_ano if i.data}
    if not {1, 12} <= meses:
        return
    if meses & set(range(4, 10)):
        raise OperacaoInvalida(
            "As datas não têm ano e vão de janeiro a dezembro. Divida o arquivo por período."
        )
    for linha in sem_ano:
        if linha.data and linha.data.month >= 10:
            linha.data = linha.data.replace(year=linha.data.year - 1)
            linha.aviso = f"Consideramos o ano de {linha.data.year}. Confira."


@transaction.atomic
def mapear(usuario, pk: int, mapa: dict) -> LoteImportacao:
    """Interpreta as linhas pelas colunas confirmadas. Refazer descarta as escolhas da prévia."""
    lote = travar(usuario, pk)
    lote.mapa, lote.estado = mapa, Estado.REVISAO
    lote.save(update_fields=["mapa", "estado"])
    linhas = list(do_corpo(lote))
    for linha in linhas:
        _interpretar(linha, mapa)
    _virar_o_ano(linhas, mapa)
    if not any(i.data and i.valor for i in linhas):
        raise OperacaoInvalida("Nenhuma linha tem data e valor com essas colunas. Confira.")
    repetidas.marcar_impressoes(lote, linhas)
    sugerir_destinos(lote, linhas, repetidas.procurar(lote, linhas))
    for linha in linhas:
        linha.erro = linha.erro or motivo_da_recusa(lote, linha)
    LinhaImportacao.objects.bulk_update(linhas, LIDOS, batch_size=BLOCO)
    return lote


@transaction.atomic
def preencher_categoria(usuario, pk: int, categoria) -> int:
    """Usa a categoria nas linhas a importar que ainda não têm uma."""
    lote = travar(usuario, pk)
    destinos = (
        [Destino.RECEITA] if categoria.natureza == "receita" else [Destino.DESPESA, Destino.COMPRA]
    )
    linhas = list(do_corpo(lote).filter(categoria=None, destino__in=destinos))
    for linha in linhas:
        linha.categoria = categoria
        linha.erro = motivo_da_recusa(lote, linha)
    LinhaImportacao.objects.bulk_update(linhas, ["categoria", "erro"], batch_size=BLOCO)
    return len(linhas)


class _Desfazer(Exception):
    """Sai do bloco para o banco descartar o que as linhas certas gravaram."""


def _gravar_todas(lote: LoteImportacao, linhas: list[LinhaImportacao], ip: str) -> bool:
    """Grava todas ou nenhuma. Cada linha recusada fica com o motivo."""
    recusadas = []
    try:
        with transaction.atomic():
            for linha in linhas:
                try:
                    with transaction.atomic():
                        linha.rota, linha.registro = gravar(lote, linha, ip)
                except forms.ValidationError as erro:
                    linha.erro = erro.messages[0][:200]
                    recusadas.append(linha)
                except OperacaoRepetida:
                    linha.erro = "Esta linha já tinha sido gravada."
                    recusadas.append(linha)
                except OperacaoInvalida as erro:
                    linha.erro = str(erro)[:200]
                    recusadas.append(linha)
            if recusadas:
                raise _Desfazer
    except _Desfazer:
        LinhaImportacao.objects.bulk_update(recusadas, ["erro"], batch_size=BLOCO)
        return False
    return True


@transaction.atomic
def _confirmar(usuario, pk: int, ip: str) -> tuple[int, int]:
    """Quantas linhas ficaram suspeitas e quantas foram recusadas."""
    # Um arquivo por vez para cada pessoa: dois lotes iguais não passam juntos pela conferência.
    if not Configuracao.objects.select_for_update().filter(usuario=usuario).first():
        raise OperacaoInvalida("Informe antes o seu saldo inicial, em Saldo e metas.")
    lote = travar(usuario, pk)
    escolhidas = list(do_corpo(lote).exclude(destino=Destino.IGNORAR).order_by("data", "numero"))
    if lote.estado != Estado.REVISAO or not escolhidas:
        raise OperacaoInvalida("Não há linhas escolhidas para importar.")
    motivos = repetidas.procurar(lote, escolhidas)
    novas = [i for i in escolhidas if i.numero in motivos and not i.repetida]
    if novas:
        for linha in novas:
            linha.repetida, linha.destino = motivos[linha.numero][:200], Destino.IGNORAR
        LinhaImportacao.objects.bulk_update(novas, ["repetida", "destino"], batch_size=BLOCO)
        return len(novas), 0
    if not _gravar_todas(lote, escolhidas, ip):
        return 0, sum(1 for i in escolhidas if i.erro)
    LinhaImportacao.objects.bulk_update(escolhidas, ["rota", "registro"], batch_size=BLOCO)
    lote.linhas.update(celulas=[], erro="")
    lote.linhas.filter(registro=None).delete()  # o que não foi importado não fica guardado
    lote.estado, lote.importado_em = Estado.IMPORTADO, timezone.now()
    lote.save(update_fields=["estado", "importado_em"])
    depois = {"linhas": len(escolhidas), "formato": lote.formato}
    registrar("importacao.confirmada", usuario=usuario, objeto=lote, depois=depois, ip=ip)
    return 0, 0


def confirmar(usuario, pk: int, ip: str) -> int:
    """Tudo ou nada. Devolve quantas linhas novas ficaram suspeitas; se houver, nada é gravado."""
    suspeitas, recusadas = _confirmar(usuario, pk, ip)
    if recusadas:  # só depois de gravar os motivos ao lado das linhas
        raise OperacaoInvalida(
            f"Nada foi importado. Linhas a corrigir: {recusadas}. Veja o motivo em cada uma."
        )
    return suspeitas


@transaction.atomic
def descartar(usuario, pk: int, ip: str) -> None:
    lote = travar(usuario, pk)
    registrar("importacao.descartada", usuario=usuario, objeto=lote, ip=ip)
    lote.delete()
