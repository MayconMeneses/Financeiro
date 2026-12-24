"""Atalhos para montar lançamentos nos testes, sempre pelos serviços reais."""

from uuid import uuid4

from apps.caixa import servicos as caixa
from apps.cartoes.consultas import extratos
from apps.cartoes.models import Cartao
from apps.cartoes.servicos import compras, faturas
from apps.categorias.models import Categoria
from apps.despesas import servicos as despesas
from apps.despesas.models import Despesa
from apps.dominio import calculos
from apps.familia import servicos as familia
from apps.familia.models import Pessoa
from apps.investimentos import servicos as investimentos
from apps.nucleo.tempo import hoje
from apps.orcamento import servicos as orcamento
from apps.receitas import servicos as receitas
from apps.reservas import servicos as reservas
from apps.reservas.models import Cofre
from apps.sobras import servicos as sobras

IP = "127.0.0.1"


def categoria(usuario, natureza="despesa", nome=None):
    minhas = Categoria.objects.do_usuario(usuario).filter(natureza=natureza)
    return minhas.get(nome=nome) if nome else minhas.first()


def saldo(usuario) -> int:
    c = caixa.configuracao(usuario)
    return calculos.saldo(c.saldo_inicial, c.data_inicial, caixa.movimentos_por_dia(usuario))


def nova_despesa(usuario, previsto=20_000, vencimento=None, paga=None, **extra):
    dados = {
        "descricao": "Energia", "categoria": categoria(usuario), "tipo": "variavel",
        "previsto": previsto, "vencimento": vencimento or hoje(), "forma": "pix",
        "responsabilidade": "pessoal", "observacoes": "",
    } | extra  # fmt: skip
    return despesas.criar(usuario, dados, chave=uuid4(), paga=paga, ip=IP)


def pagar(usuario, despesa, valor, *, quitar=False, data=None, chave=None):
    return despesas.pagar(
        usuario, despesa.pk, chave=chave or uuid4(), valor=valor, data=data or hoje(),
        forma="pix", quitar=quitar, ip=IP,
    )  # fmt: skip


def nova_receita(usuario, previsto=250_000, data=None, recebida=None, **extra):
    dados = {
        "descricao": "Trabalho", "origem": "", "categoria": categoria(usuario, "receita"),
        "previsto": previsto, "data_prevista": data or hoje(), "extraordinaria": False,
        "observacoes": "",
    } | extra  # fmt: skip
    return receitas.criar(usuario, dados, chave=uuid4(), recebida=recebida, ip=IP)


def receber(usuario, receita, valor, *, encerrar=False, data=None):
    return receitas.receber(
        usuario, receita.pk, chave=uuid4(), valor=valor, data=data or hoje(), forma="pix",
        encerrar=encerrar, ip=IP,
    )  # fmt: skip


def atual(usuario, despesa) -> Despesa:
    return Despesa.objects.do_usuario(usuario).com_total().get(pk=despesa.pk)


def cartao(usuario, nome="Nubank") -> Cartao:
    faturas.criar_iniciais(usuario, IP)
    return Cartao.objects.get(usuario=usuario, nome=nome)


def nova_compra(usuario, valor=30_000, vezes=1, *, onde=None, primeira=None, parcela=None, **extra):
    dados = dict.fromkeys(compras.CAMPOS) | {
        "cartao": onde or cartao(usuario), "descricao": "Mercado", "estabelecimento": "",
        "categoria": categoria(usuario), "responsabilidade": "pessoal", "observacoes": "",
        "custo_informado": "", "condicoes": "", "data": hoje(), "valor_total": valor,
        "parcelas_total": vezes, "pagas_antes": 0, "existente": False,
    } | extra  # fmt: skip
    return compras.criar(
        usuario, dados, chave=uuid4(), primeira=primeira, valor_parcela=parcela, ip=IP
    )


def pagar_fatura(usuario, fatura, valor, *, chave=None):
    return faturas.pagar(
        usuario, fatura.pk, chave=chave or uuid4(), valor=valor, data=hoje(), forma="pix", ip=IP
    )


def obrigacao(usuario) -> int:
    return sum(e.restante for e in extratos(usuario))


def orcar(usuario, nome, valor, *, mes=None, so_este_mes=False):
    orcamento.definir(
        usuario, categoria(usuario, nome=nome), mes=mes or hoje().replace(day=1), valor=valor,
        so_este_mes=so_este_mes, ip=IP,
    )  # fmt: skip


def pessoa(usuario, nome="João"):
    return Pessoa.objects.filter(usuario=usuario, nome=nome).first() or familia.salvar_pessoa(
        usuario, None, nome=nome, arquivada=False, ip=IP
    )


def dividir(usuario, conta, valor, quem=None):
    alvo = "despesa" if isinstance(conta, Despesa) else "compra"
    return familia.dividir(
        usuario, alvo, conta.pk, pessoa=quem or pessoa(usuario), valor=valor, ip=IP
    )


def reembolsar(usuario, divisao, valor):
    return familia.receber(
        usuario, divisao.pk, chave=uuid4(), valor=valor, data=hoje(), forma="pix", ip=IP
    )


def reserva(usuario, **dados):
    atual = Cofre.objects.filter(usuario=usuario, tipo="reserva").first()
    return atual or reservas.salvar(usuario, None, "reserva", {"nome": "Reserva"} | dados, IP)


def objetivo(usuario, nome="Celular", meta=100_000, **dados):
    return reservas.salvar(usuario, None, "objetivo", {"nome": nome, "meta": meta} | dados, IP)


def guardar(usuario, cofre, valor):
    reservas.guardar(usuario, cofre.pk, chave=uuid4(), valor=valor, ip=IP)


def retirar(usuario, cofre, valor):
    reservas.retirar(usuario, cofre.pk, chave=uuid4(), valor=valor, motivo="Teste", ip=IP)


def investir(
    usuario,
    valor=10_000,
    *,
    cofre=None,
    existia=False,
    reservado=False,
    data_do_evento=None,
    **extra,
):
    dados = {
        "nome": "Caixinha", "instituicao": "Banco", "tipo": "caixinha", "liquidez": "",
        "cofre": cofre, "observacoes": "",
    } | extra  # fmt: skip
    return investimentos.criar(
        usuario, dados, chave=uuid4(), ja_existia=existia, valor=valor,
        data=data_do_evento or hoje(), forma="pix",
        do_reservado=reservado, ciente=False, ip=IP,
    )  # fmt: skip


def evento(usuario, investimento, tipo, valor, **extra):
    extra = {"data": hoje()} | extra
    return investimentos.registrar_evento(
        usuario, investimento.pk, tipo, valor=valor, ip=IP, **extra
    )


def destinar(usuario, despesa, valor, destino):
    return sobras.destinar(usuario, despesa.pk, chave=uuid4(), valor=valor, destino=destino, ip=IP)


def estornar_unico(usuario, investimento):
    """Estorna o último registro do investimento."""
    atual = type(investimento).objects.get(pk=investimento.pk)
    investimentos.estornar(usuario, atual.ultimo.pk, IP)
