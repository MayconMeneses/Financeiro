"""Valida cada linha pelos formulários das telas e grava pelos serviços das telas."""

from uuid import UUID, uuid5

from django import forms

from apps.cartoes.forms import CompraForm, PagarFaturaForm
from apps.cartoes.models import Fatura
from apps.cartoes.servicos import compras, faturas
from apps.cartoes.telas.compras import dados_da_compra
from apps.despesas import servicos as despesas
from apps.despesas.forms import DespesaForm, PagarForm
from apps.despesas.models import Despesa
from apps.dominio.dinheiro import escrever_numero
from apps.importacao.faturas import recusa_por_vencimento
from apps.importacao.models import LinhaImportacao, LoteImportacao
from apps.receitas import servicos as receitas
from apps.receitas.forms import ReceberForm, ReceitaForm
from apps.receitas.models import Receita

Destino = LinhaImportacao.Destino
SAIDAS = (Destino.DESPESA, Destino.BAIXAR, Destino.QUITAR, Destino.FATURA)
ENTRADAS = (Destino.RECEITA, Destino.RECEBER, Destino.ENCERRAR)
ESPACO = UUID("5a1c5d5e-6f0e-4b7f-9a53-0d2f3f1f7c11")
SUMIU = "O lançamento escolhido não está mais em aberto."


def chave_da(linha: LinhaImportacao) -> UUID:
    """Sempre a mesma para a mesma linha: repetir a confirmação não grava de novo."""
    return uuid5(ESPACO, f"{linha.lote_id}:{linha.numero}")


def _restante(modelo, linha: LinhaImportacao) -> int:
    achado = modelo.objects.do_usuario(linha.usuario_id).filter(pk=linha.alvo).com_total().first()
    if achado is None or not achado.restante:
        raise forms.ValidationError(SUMIU)
    return achado.restante


def _formulario(lote: LoteImportacao, linha: LinhaImportacao) -> forms.Form:
    comum = {"chave": str(chave_da(linha)), "forma": linha.forma}
    valor, dia = escrever_numero(abs(linha.valor or 0)), str(linha.data or "")
    novo = comum | {
        "descricao": linha.descricao, "previsto": valor, "categoria": linha.categoria_id,
        "responsabilidade": "pessoal", "tipo": "variavel",
    }  # fmt: skip
    baixa = comum | {"valor": valor, "data": dia}
    usuario = lote.usuario
    match linha.destino:
        case Destino.DESPESA:
            return DespesaForm(novo | {"vencimento": dia, "paga": "on"}, usuario=usuario)
        case Destino.RECEITA:
            return ReceitaForm(novo | {"data_prevista": dia, "recebida": "on"}, usuario=usuario)
        case Destino.COMPRA:
            compra = {"valor_total": valor, "parcelas_total": 1, "cartao": lote.cartao_id}
            return CompraForm(novo | compra | {"data": dia}, usuario=usuario)
        case Destino.BAIXAR | Destino.QUITAR:
            dados = baixa | {"quitar": "sim" if linha.destino == Destino.QUITAR else "nao"}
            return PagarForm(dados, usuario=usuario, restante=_restante(Despesa, linha))
        case Destino.RECEBER | Destino.ENCERRAR:
            dados = baixa | {"encerrar": "sim" if linha.destino == Destino.ENCERRAR else "nao"}
            return ReceberForm(dados, usuario=usuario, restante=_restante(Receita, linha))
        case Destino.FATURA:
            if not Fatura.objects.do_usuario(usuario).filter(pk=linha.alvo).exists():
                raise forms.ValidationError(SUMIU)
            return PagarFaturaForm(baixa, usuario=usuario)
    raise forms.ValidationError("Destino desconhecido.")


def validado(lote: LoteImportacao, linha: LinhaImportacao) -> forms.Form:
    """Formulário já conferido. Levanta ValidationError com o motivo da recusa."""
    valor = linha.valor or 0
    if linha.data is None or not valor:
        raise forms.ValidationError("Informe a data e o valor.")
    if (linha.destino == Destino.COMPRA) != bool(lote.cartao_id):
        raise forms.ValidationError("Este destino não combina com a origem do arquivo.")
    if linha.destino in ENTRADAS and valor < 0 or linha.destino not in ENTRADAS and valor > 0:
        raise forms.ValidationError("O destino não combina com o sinal do valor.")
    if lote.cartao and (recusa := recusa_por_vencimento(lote.cartao, linha.data)):
        raise forms.ValidationError(recusa)
    form = _formulario(lote, linha)
    if not form.is_valid():
        campo, erros = next(iter(form.errors.items()))
        if campo == "categoria":
            raise forms.ValidationError("Escolha a categoria.")
        rotulo = form.fields[campo].label if campo in form.fields else ""
        raise forms.ValidationError(f"{rotulo}: {erros[0]}" if rotulo else erros[0])
    return form


def motivo_da_recusa(lote: LoteImportacao, linha: LinhaImportacao) -> str:
    if linha.destino == Destino.IGNORAR:
        return ""
    try:
        validado(lote, linha)
    except forms.ValidationError as erro:
        return erro.messages[0][:200]
    return ""


def gravar(lote: LoteImportacao, linha: LinhaImportacao, ip: str) -> tuple[str, int]:
    """Cria o lançamento e devolve a rota e o número dele."""
    form = validado(lote, linha)
    usuario, chave, limpos = lote.usuario, chave_da(linha), form.cleaned_data
    pago = {"valor": abs(linha.valor or 0), "data": linha.data, "forma": linha.forma}
    alvo = linha.alvo or 0
    match linha.destino:
        case Destino.DESPESA:
            nova = despesas.criar(usuario, limpos, chave=chave, paga=pago, ip=ip)
            return "despesas:detalhe", nova.pk
        case Destino.RECEITA:
            receita = receitas.criar(usuario, limpos, chave=chave, recebida=pago, ip=ip)
            return "receitas:detalhe", receita.pk
        case Destino.COMPRA:
            compra = compras.criar(
                usuario, dados_da_compra(form, False), chave=chave, primeira=None,
                valor_parcela=None, ip=ip,
            )  # fmt: skip
            return "cartoes:compra", compra.pk
        case Destino.BAIXAR | Destino.QUITAR:
            quitar = linha.destino == Destino.QUITAR
            despesas.pagar(usuario, alvo, chave=chave, quitar=quitar, ip=ip, **pago)
            return "despesas:detalhe", alvo
        case Destino.RECEBER | Destino.ENCERRAR:
            encerrar = linha.destino == Destino.ENCERRAR
            receitas.receber(usuario, alvo, chave=chave, encerrar=encerrar, ip=ip, **pago)
            return "receitas:detalhe", alvo
    faturas.pagar(
        usuario, alvo, chave=chave, valor=limpos["valor"], data=limpos["data"],
        forma=linha.forma, ip=ip,
    )  # fmt: skip
    return "cartoes:fatura", alvo
