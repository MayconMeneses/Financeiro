"""Procura o que já foi lançado. Só avisa: quem decide é a pessoa."""

import hashlib
from collections import Counter
from collections.abc import Sequence
from datetime import date, timedelta

from django.utils.timezone import localtime

from apps.caixa.models import Movimento
from apps.cartoes.models import Compra
from apps.importacao.interpretar import simples
from apps.importacao.models import LinhaImportacao, LoteImportacao

DIAS = 3


def marcar_impressoes(lote: LoteImportacao, linhas: Sequence[LinhaImportacao]) -> None:
    """Identidade da linha pelo que veio no arquivo. A ocorrência separa linhas iguais."""
    vistas: Counter = Counter()
    for linha in linhas:
        if linha.data is None or not linha.valor:
            linha.impressao = ""
            continue
        base = f"{lote.cartao_id or 'conta'}|{linha.data}|{linha.valor}|{simples(linha.descricao)}"
        vistas[base] += 1
        linha.impressao = hashlib.sha256(f"{base}|{vistas[base]}".encode()).hexdigest()


def _lancados(lote: LoteImportacao, inicio: date, fim: date) -> dict[int, list[tuple[date, str]]]:
    """Valor com sinal → datas e descrições já existentes."""
    achados: dict[int, list[tuple[date, str]]] = {}
    if lote.cartao_id:
        compras = Compra.objects.filter(
            usuario=lote.usuario_id, cartao=lote.cartao_id, cancelada_em=None,
            data__range=(inicio, fim),
        )  # fmt: skip
        for valor, data, texto in compras.values_list("valor_total", "data", "descricao"):
            if data:
                achados.setdefault(-valor, []).append((data, texto))
        return achados
    movimentos = Movimento.objects.filter(
        usuario=lote.usuario_id, estorna=None, estornado_por=None, data__range=(inicio, fim)
    )
    for valor, data, texto in movimentos.values_list("valor", "data", "descricao"):
        achados.setdefault(valor, []).append((data, texto))
    return achados


def procurar(lote: LoteImportacao, linhas: Sequence[LinhaImportacao]) -> dict[int, str]:
    """Número da linha → motivo da suspeita."""
    boas = [(i, i.data, i.valor) for i in linhas if i.data and i.valor]
    if not boas:
        return {}
    folga = timedelta(days=DIAS)
    datas = [data for _, data, _ in boas]
    lancados = _lancados(lote, min(datas) - folga, max(datas) + folga)
    antes = dict(
        LinhaImportacao.objects.filter(
            usuario=lote.usuario_id,
            impressao__in={i.impressao for i, _, _ in boas if i.impressao},
            registro__isnull=False,
        ).values_list("impressao", "lote__importado_em")
    )
    vistas: dict[tuple, int] = {}
    motivos: dict[int, str] = {}
    for i, dia, valor in boas:
        igual = (dia, valor, simples(i.descricao))
        if i.impressao in antes:
            motivos[i.numero] = f"Já importada em {localtime(antes[i.impressao]):%d/%m/%Y}."
        elif perto := [x for x in lancados.get(valor, []) if abs(x[0] - dia) <= folga]:
            data, texto = min(perto, key=lambda x, d=dia: abs(x[0] - d))  # type: ignore[misc]
            motivos[i.numero] = f"Já existe “{texto[:80]}” em {data:%d/%m/%Y}, com o mesmo valor."
        elif igual in vistas:
            motivos[i.numero] = f"Igual à linha {vistas[igual]} deste arquivo."
        vistas.setdefault(igual, i.numero)
    return motivos
