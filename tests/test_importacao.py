"""Do arquivo ao lançamento: nada antes de confirmar, nada em dobro, tudo ou nada."""

from datetime import date
from threading import Barrier, Thread

import pytest
from django.db import connections

from apps.auditoria.models import Evento
from apps.caixa.models import Configuracao, Movimento
from apps.caixa.servicos import OperacaoInvalida
from apps.cartoes.models import Compra, Fatura
from apps.despesas.models import Despesa
from apps.importacao import servicos
from apps.importacao.interpretar import sugerir
from apps.importacao.models import LinhaImportacao, LoteImportacao
from apps.nucleo.tempo import hoje
from apps.receitas.models import Receita
from tests.apoio import (
    IP,
    atual,
    cartao,
    categoria,
    nova_compra,
    nova_despesa,
    nova_receita,
    obrigacao,
    pagar,
    pagar_fatura,
    saldo,
)
from tests.conftest import criar_usuario

HOJE = f"{hoje():%d/%m/%Y}"


def arquivo(*linhas) -> bytes:
    return "\n".join(["Data;Descrição;Valor", *linhas]).encode()


def preparar(usuario, *linhas, onde=None, **mapa) -> LoteImportacao:
    lote, _ = servicos.receber(usuario, "extrato.csv", arquivo(*linhas), onde, IP)
    celulas = list(lote.linhas.values_list("celulas", flat=True))
    base = sugerir(celulas, cartao=bool(onde)) | {"ordem": "dma"}
    base["sinal"] = base["sinal"] or "negativo"
    return servicos.mapear(usuario, lote.pk, base | mapa)


def categorizar(lote) -> None:
    for natureza in ("despesa", "receita"):
        servicos.preencher_categoria(lote.usuario, lote.pk, categoria(lote.usuario, natureza))


def destinos(lote) -> list[str]:
    return list(servicos.do_corpo(lote).values_list("destino", flat=True))


@pytest.mark.django_db
def test_nada_e_lancado_antes_de_confirmar(ana):
    lote = preparar(ana, f"{HOJE};Padaria;-12,50", f"{HOJE};Bico;80,00")
    assert destinos(lote) == ["despesa", "receita"]
    assert not Movimento.objects.exists()
    with pytest.raises(OperacaoInvalida, match="a corrigir: 2"):  # falta a categoria
        servicos.confirmar(ana, lote.pk, IP)
    assert not Movimento.objects.exists()
    categorizar(lote)
    assert servicos.confirmar(ana, lote.pk, IP) == 0
    assert saldo(ana) == 50_000 - 1_250 + 8_000
    assert atual(ana, Despesa.objects.get()).situacao == "paga"
    lote.refresh_from_db()
    assert lote.estado == "importado"
    assert set(lote.linhas.values_list("registro", flat=True)) == {
        Despesa.objects.get().pk, Receita.objects.get().pk
    }  # fmt: skip
    assert not lote.linhas.exclude(celulas=[]).exists()  # o conteúdo bruto não fica
    eventos = set(Evento.objects.values_list("operacao", flat=True))
    assert {"importacao.enviada", "importacao.confirmada", "despesa.paga"} <= eventos


@pytest.mark.django_db
def test_erro_na_ultima_linha_nao_grava_nada(ana):
    lote = preparar(ana, f"{HOJE};A;-1,00", f"{HOJE};B;-2,00")
    categorizar(lote)
    servicos.do_corpo(lote).filter(descricao="B").update(categoria=None)
    antes = Evento.objects.count()
    with pytest.raises(OperacaoInvalida, match="Nada foi importado. Linhas a corrigir: 1"):
        servicos.confirmar(ana, lote.pk, IP)
    assert not Despesa.objects.exists()
    assert not Movimento.objects.exists()
    assert Evento.objects.count() == antes
    erros = dict(servicos.do_corpo(lote).values_list("descricao", "erro"))
    assert erros == {"A": "", "B": "Escolha a categoria."}


@pytest.mark.django_db
def test_confirmar_de_novo_e_reimportar_nao_duplicam(ana):
    linhas = (f"{HOJE};Padaria;-12,50", f"{HOJE};Farmácia;-30,00")
    lote = preparar(ana, *linhas)
    categorizar(lote)
    servicos.confirmar(ana, lote.pk, IP)
    with pytest.raises(OperacaoInvalida, match="já foi concluída"):
        servicos.confirmar(ana, lote.pk, IP)
    outro = preparar(ana, *linhas, f"{HOJE};Novidade;-5,00")  # período que se sobrepõe
    assert destinos(outro) == ["ignorar", "ignorar", "despesa"]
    repetidas = servicos.do_corpo(outro).exclude(repetida="")
    assert all(i.repetida.startswith("Já importada") for i in repetidas)
    assert repetidas.count() == 2
    categorizar(outro)
    servicos.confirmar(ana, outro.pk, IP)
    assert Despesa.objects.count() == 3


@pytest.mark.django_db
def test_lancamento_manual_e_linha_igual_vem_desmarcados(ana):
    pagar(ana, nova_despesa(ana, 1_250, descricao="Pão"), 1_250)
    lote = preparar(ana, f"{HOJE};PADARIA X;-12,50", f"{HOJE};Uber;-9,00", f"{HOJE};Uber;-9,00")
    motivos = list(servicos.do_corpo(lote).values_list("repetida", flat=True))
    assert "Já existe “Pão”" in motivos[0]
    assert motivos[1] == ""
    assert "Igual à linha 3" in motivos[2]
    assert destinos(lote) == ["ignorar", "despesa", "ignorar"]
    servicos.do_corpo(lote).filter(numero=4).update(destino="despesa")  # a pessoa decide
    categorizar(lote)
    assert servicos.confirmar(ana, lote.pk, IP) == 0
    assert Despesa.objects.filter(descricao="Uber").count() == 2


@pytest.mark.django_db
def test_lancado_a_mao_depois_da_previa_segura_a_confirmacao(ana):
    lote = preparar(ana, f"{HOJE};Padaria;-12,50")
    categorizar(lote)
    pagar(ana, nova_despesa(ana, 1_250), 1_250)
    assert servicos.confirmar(ana, lote.pk, IP) == 1
    assert Despesa.objects.count() == 1
    assert destinos(lote) == ["ignorar"]


@pytest.mark.django_db
def test_baixa_conta_receita_e_fatura_ja_cadastradas(ana):
    conta, receita = nova_despesa(ana, 15_000), nova_receita(ana, 90_000)
    nova_compra(ana, 7_000)
    lote = preparar(
        ana, f"{HOJE};BOLETO ENERGIA;-150,00", f"{HOJE};SALARIO;900,00",
        f"{HOJE};PAGAMENTO FATURA;-60,00",
    )  # fmt: skip
    assert destinos(lote) == ["baixar", "receber", "ignorar"]  # valor diferente da fatura: pergunta
    fatura = Fatura.objects.get(parcelas__isnull=False)
    servicos.do_corpo(lote).filter(numero=4).update(destino="fatura", alvo=fatura.pk)
    servicos.confirmar(ana, lote.pk, IP)
    assert atual(ana, conta).restante == 0
    assert Receita.objects.com_total().get(pk=receita.pk).restante == 0
    assert obrigacao(ana) == 1_000
    assert Despesa.objects.count() == 1  # pagar fatura não cria despesa
    assert saldo(ana) == 50_000 - 15_000 + 90_000 - 6_000


@pytest.mark.django_db
def test_na_duvida_nao_importa_e_explica(ana):
    nova_despesa(ana, 5_000, descricao="Luz")
    nova_despesa(ana, 5_000, descricao="Água")
    lote = preparar(
        ana, f"{HOJE};Conta;-50,00", f"{HOJE};Aplicação RDB;-200,00",
        f"{HOJE};Pagamento de fatura;-33,00", "Total;;-283,00", "31/02/2026;X;-1,00",
    )  # fmt: skip
    assert set(destinos(lote)) == {"ignorar"}
    linhas = list(servicos.do_corpo(lote))
    assert "Mais de um lançamento" in linhas[0].aviso
    assert "dinheiro guardado" in linhas[1].aviso
    assert "não é uma nova despesa" in linhas[2].aviso
    assert linhas[3].erro == "Data não reconhecida."
    assert linhas[4].erro == "Data que não existe."


@pytest.mark.django_db
def test_fatura_de_cartao_vira_compra_e_nao_inventa_parcelas(ana):
    onde = cartao(ana)
    lote = preparar(
        ana, f"{HOJE};Mercado;45,90", f"{HOJE};Loja 3/10;100,00",
        f"{HOJE};Pagamento recebido;-300,00", onde=onde,
    )  # fmt: skip
    assert destinos(lote) == ["compra", "ignorar", "ignorar"]
    assert "Parcelamentos existentes" in servicos.do_corpo(lote).get(numero=3).aviso
    categorizar(lote)
    servicos.confirmar(ana, lote.pk, IP)
    compra = Compra.objects.get()
    assert (compra.valor_total, compra.parcelas_total) == (4_590, 1)
    assert saldo(ana) == 50_000  # compra no cartão não mexe no caixa
    assert obrigacao(ana) == 4_590
    outro = preparar(ana, f"{HOJE};MERCADO SP;45,90", onde=onde)
    assert "Já existe" in servicos.do_corpo(outro).get().repetida


@pytest.mark.django_db
def test_compra_de_fatura_vencida_ou_paga_e_avisada_na_previa(ana, relogio):
    relogio(date(2026, 11, 20))
    onde = cartao(ana)
    pagar_fatura(ana, nova_compra(ana, 1_000, onde=onde).parcelas.get().fatura, 1_000)
    relogio(date(2026, 12, 3))  # fecha dia 1 e vence dia 7
    lote = preparar(
        ana, "20/11/2026;Paga;10,50", "10/09/2026;Velha;20,00", "02/12/2026;Nova;30,00", onde=onde
    )
    assert destinos(lote) == ["ignorar", "ignorar", "compra"]
    avisos = list(servicos.do_corpo(lote).values_list("aviso", flat=True))
    assert "já paga" in avisos[0]
    assert "já venceu" in avisos[1]
    assert Fatura.objects.count() == 1  # a prévia não cria faturas
    categorizar(lote)
    servicos.do_corpo(lote).update(destino="compra", categoria=categoria(ana))  # insiste
    with pytest.raises(OperacaoInvalida, match="a corrigir: 2"):
        servicos.confirmar(ana, lote.pk, IP)
    assert Compra.objects.count() == 1
    assert servicos.do_corpo(lote).exclude(erro="").count() == 2


@pytest.mark.django_db
def test_datas_sem_ano_na_virada(ana):
    lote = preparar(ana, "28/12;A;-1,00", "03/01;B;-2,00", ano=2027)
    linhas = list(servicos.do_corpo(lote))
    assert [i.data for i in linhas] == [date(2026, 12, 28), date(2027, 1, 3)]
    assert "2026" in linhas[0].aviso
    with pytest.raises(OperacaoInvalida, match="Divida o arquivo"):
        preparar(ana, "28/12;A;-1,00", "03/01;B;-2,00", "05/06;C;-2,00", ano=2027)


@pytest.mark.django_db
def test_sem_saldo_inicial_explica_em_vez_de_falhar(ana, cliente_ana):
    lote = preparar(ana, f"{HOJE};A;-1,00")
    Configuracao.objects.all().delete()
    with pytest.raises(OperacaoInvalida, match="saldo inicial"):
        servicos.confirmar(ana, lote.pk, IP)
    assert cliente_ana.get("/importar/").url == "/saldo/"


@pytest.mark.django_db
def test_anterior_ao_saldo_inicial_nao_muda_o_saldo(ana):
    lote = preparar(ana, "10/01/2020;Antiga;-40,00")
    categorizar(lote)
    servicos.confirmar(ana, lote.pk, IP)
    assert Despesa.objects.get().vencimento == date(2020, 1, 10)
    assert saldo(ana) == 50_000


@pytest.mark.django_db
def test_colunas_separadas_e_ano_informado(ana):
    texto = "Dia;Texto;Crédito;Débito\n02/01;Pix;10,00;\n03/01;Luz;;-20,00\n"
    lote, _ = servicos.receber(ana, "e.csv", texto.encode(), None, IP)
    mapa = {
        "cabecalho": 1, "data": 0, "descricao": 1, "valor": None, "entrada": 2, "saida": 3,
        "ordem": "dma", "decimal": "virgula", "sinal": "", "ano": hoje().year,
    }  # fmt: skip
    lote = servicos.mapear(ana, lote.pk, mapa)
    assert list(servicos.do_corpo(lote).values_list("valor", "data")) == [
        (1_000, date(hoje().year, 1, 2)), (-2_000, date(hoje().year, 1, 3)),
    ]  # fmt: skip


@pytest.mark.django_db
def test_mesmo_arquivo_pendente_continua_e_numero_de_cartao_some(ana):
    dados = arquivo(f"{HOJE};COMPRA 4111 1111 1111 1111;-1,00")
    lote, pendente = servicos.receber(ana, "e.csv", dados, None, IP)
    assert not pendente
    assert servicos.receber(ana, "e.csv", dados, None, IP) == (lote, True)
    assert lote.linhas.get(numero=2).celulas[1] == "COMPRA •••• 1111"
    servicos.descartar(ana, lote.pk, IP)
    assert not LinhaImportacao.objects.exists()


@pytest.mark.usefixtures("banco_real")
@pytest.mark.parametrize("mesmo_lote", [True, False])
def test_confirmacoes_simultaneas_lancam_uma_vez(mesmo_lote):
    """Dois cliques no mesmo lote, ou o mesmo período em dois arquivos, ao mesmo tempo."""
    ana = criar_usuario("Ana")
    lotes = [preparar(ana, f"{HOJE};Padaria;-12,50")]
    lotes.append(lotes[0] if mesmo_lote else preparar(ana, f"{HOJE};Padaria;-12,50", "fim"))
    for lote in lotes:
        categorizar(lote)
    largada, saidas = Barrier(2), []

    def clicar(lote):
        largada.wait()
        try:
            saidas.append(servicos.confirmar(ana, lote.pk, IP))
        except OperacaoInvalida:
            saidas.append(1)
        finally:
            connections.close_all()

    tarefas = [Thread(target=clicar, args=(i,)) for i in lotes]
    [t.start() for t in tarefas]
    [t.join(20) for t in tarefas]
    assert sorted(saidas) == [0, 1]
    assert Despesa.objects.count() == 1
    assert saldo(ana) == 48_750
