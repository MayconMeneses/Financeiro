"""Exportação completa e exclusão da conta."""

import csv
import io
import json
import zipfile
from datetime import timedelta
from pathlib import Path

import pytest
from django.apps import apps
from django.db import connection, transaction
from django.db.utils import DatabaseError, ProgrammingError
from django.utils import timezone

from apps.auditoria.models import Evento
from apps.comprovantes.models import Comprovante
from apps.contas.limites import reservar
from apps.contas.models import LimiteTentativa, Usuario
from apps.copias import executar
from apps.despesas.models import Despesa
from apps.importacao.models import LoteImportacao
from apps.nucleo.isolamento import como_usuario
from apps.nucleo.retencao import limpar_vencidos
from apps.privacidade import exportar
from tests.conftest import SENHA, entrar
from tests.povoar import PDF, povoar, quantos

pytestmark = pytest.mark.django_db
BAIXAR, EXCLUIR = "/conta/dados/baixar/", "/conta/dados/excluir/"


def abrir(resposta) -> zipfile.ZipFile:
    pacote = zipfile.ZipFile(io.BytesIO(b"".join(resposta.streaming_content)))
    assert pacote.testzip() is None
    return pacote


def test_exporta_tudo_e_so_da_propria_conta(cliente_ana, ana, bruno):
    povoar(ana, cliente_ana)
    povoar(bruno, entrar(email="bruno@exemplo.test")[0])
    r = cliente_ana.post(BAIXAR, {"exportar-senha_atual": SENHA})
    assert r.status_code == 200
    assert "attachment" in r["Content-Disposition"]
    pacote = abrir(r)
    dados = json.loads(pacote.read("dados.json"))
    for tabela, n in quantos(ana).items():
        if tabela in exportar.FORA:
            assert tabela not in dados
            continue
        assert len(dados[tabela]) == n, tabela
        assert {linha["usuario_id"] for linha in dados[tabela]} == {ana.pk}, tabela
        planilha = pacote.read(f"planilhas/{tabela}.csv").decode("utf-8-sig")
        assert len(list(csv.reader(io.StringIO(planilha), delimiter=";"))) == n + 1, tabela
    assert [u["email"] for u in dados["usuario"]] == [ana.email]
    meu = Comprovante.objects.get(usuario=ana)
    arquivos = [n for n in pacote.namelist() if n.startswith("comprovantes/")]
    assert arquivos == [f"comprovantes/{meu.pk}.pdf"]
    assert pacote.read(arquivos[0]) == PDF


def test_exportacao_nao_leva_segredo_nem_formula(cliente_ana, ana):
    povoar(ana, cliente_ana)
    pacote = abrir(cliente_ana.post(BAIXAR, {"exportar-senha_atual": SENHA}))
    tudo = b"".join(pacote.read(n) for n in pacote.namelist()).decode("utf-8", "replace")
    assert "argon2" not in tudo
    assert ana.password not in tudo
    codigos = ana.codigorecuperacao_set.values_list("codigo_hash", flat=True)
    assert not [c for c in codigos if c in tudo]
    planilha = pacote.read("planilhas/despesa.csv").decode("utf-8-sig")
    linhas = list(csv.DictReader(io.StringIO(planilha), delimiter=";"))
    perigosa = next(x for x in linhas if "perigosa" in x["descricao"])
    assert perigosa["descricao"] == "'=1+1 perigosa"
    assert perigosa["previsto"] == "200,00"


def test_toda_tabela_nova_exige_decisao_sobre_a_exportacao():
    nossos = [c for c in apps.get_app_configs() if c.name.startswith("apps.")]
    tabelas = {m._meta.db_table for c in nossos for m in c.get_models()}
    exportadas = {m._meta.db_table for m in exportar.modelos()}
    assert exportadas | set(exportar.FORA) == tabelas
    assert not exportadas & set(exportar.FORA)


@pytest.mark.parametrize("url", [BAIXAR, EXCLUIR])
def test_exige_senha_e_limita_tentativas(cliente_ana, ana, url):
    prefixo = "exportar" if url == BAIXAR else "excluir"
    dados = {f"{prefixo}-senha_atual": "errada", f"{prefixo}-confirmacao": "EXCLUIR"}
    respostas = [cliente_ana.post(url, dados).status_code for _ in range(6)]
    assert respostas == [422] * 5 + [429]
    assert Usuario.objects.filter(pk=ana.pk).exists()
    assert not Evento.objects.filter(operacao="dados.exportados").exists()


def test_excluir_exige_a_frase(cliente_ana, ana):
    r = cliente_ana.post(EXCLUIR, {"excluir-senha_atual": SENHA, "excluir-confirmacao": "sim"})
    assert r.status_code == 422
    assert Usuario.objects.filter(pk=ana.pk).exists()


def test_exclui_tudo_de_uma_conta_e_nada_da_outra(cliente_ana, ana, bruno, monkeypatch):
    chamadas = []
    monkeypatch.setattr(executar, "rodar", lambda acao: chamadas.append(acao) or (True, ""))
    Usuario.objects.update(administrador=False)  # quem administra não sai deixando outras contas
    povoar(ana, cliente_ana)
    povoar(bruno, entrar(email="bruno@exemplo.test")[0])
    antes, eventos = quantos(bruno), Evento.objects.filter(usuario=ana).count()
    total = Evento.objects.count()
    pk, email = ana.pk, ana.email
    reservar(email, "10.0.0.9")
    contadores = LimiteTentativa.objects.count()

    dados = {"excluir-senha_atual": SENHA, "excluir-confirmacao": "excluir"}
    r = cliente_ana.post(EXCLUIR, dados, follow=True)
    assert "Conta excluída" in r.content.decode()
    assert not Usuario.objects.filter(pk=pk).exists()
    assert not any(quantos(pk).values())
    assert quantos(bruno) == antes
    assert chamadas == []  # as cópias só saem quando pedido
    assert LimiteTentativa.objects.count() < contadores

    # O histórico continua com a mesma quantidade, sem nada que identifique.
    anonimos = Evento.objects.filter(usuario=None)
    assert anonimos.count() >= eventos
    assert Evento.objects.count() == total + 1  # a própria exclusão
    assert not anonimos.exclude(objeto_id="", antes=None, depois=None, endereco_ip=None).exists()
    assert cliente_ana.get("/").status_code == 302


def test_excluir_a_unica_conta_reabre_o_cadastro_e_apaga_copias(cliente_ana, monkeypatch):
    chamadas = []
    monkeypatch.setattr(executar, "rodar", lambda acao: chamadas.append(acao) or (True, ""))
    dados = {"excluir-senha_atual": SENHA, "excluir-confirmacao": "EXCLUIR"}
    r = cliente_ana.post(EXCLUIR, dados | {"excluir-apagar_copias": "on"}, follow=True)
    assert "cópias de segurança deste computador foram apagadas" in r.content.decode()
    assert chamadas == ["apagar-tudo"]
    assert cliente_ana.get("/conta/cadastrar/").status_code == 200


def test_falha_ao_apagar_copias_e_avisada(cliente_ana, monkeypatch):
    monkeypatch.setattr(executar, "rodar", lambda acao: (False, "Motivo."))
    dados = {"excluir-senha_atual": SENHA, "excluir-confirmacao": "EXCLUIR"}
    r = cliente_ana.post(EXCLUIR, dados | {"excluir-apagar_copias": "on"}, follow=True)
    assert "Nem todas as cópias foram apagadas. Motivo." in r.content.decode()


def test_quem_nao_instalou_o_sistema_nao_apaga_as_copias(ana, bruno, monkeypatch):
    monkeypatch.setattr(executar, "rodar", lambda acao: pytest.fail("não podia apagar"))
    cliente = entrar(email="bruno@exemplo.test")[0]
    assert "Apagar também as cópias" not in cliente.get("/conta/dados/").content.decode()
    dados = {"excluir-senha_atual": SENHA, "excluir-confirmacao": "EXCLUIR"}
    cliente.post(EXCLUIR, dados | {"excluir-apagar_copias": "on"})
    assert not Usuario.objects.filter(pk=bruno.pk).exists()


def test_funcao_de_exclusao_nao_e_publica_e_recusa_conta_inexistente():
    with connection.cursor() as c:
        c.execute(
            "SELECT proacl::text, prosecdef, proconfig::text FROM pg_proc "
            "WHERE proname = 'excluir_conta'"
        )
        permissoes, do_dono, configuracao = c.fetchone()
    assert "fin_app_teste=X" in permissoes
    assert "{=X" not in permissoes
    assert ",=X" not in permissoes
    assert do_dono
    assert "search_path" in configuracao
    with (
        pytest.raises(DatabaseError, match="conta inexistente"),
        como_usuario(99_999),
        connection.cursor() as c,
    ):
        c.execute("SELECT excluir_conta(99999)")


def test_aplicacao_continua_sem_apagar_o_historico(ana):
    with (
        pytest.raises(ProgrammingError),
        transaction.atomic(),
        connection.cursor() as c,
    ):
        c.execute("DELETE FROM movimento_caixa WHERE usuario_id = %s", [ana.pk])


def test_retencao_apaga_so_o_que_venceu(cliente_ana, ana):
    povoar(ana, cliente_ana)
    lote = LoteImportacao.objects.get()
    limpar_vencidos()
    assert LoteImportacao.objects.filter(pk=lote.pk).exists()
    LoteImportacao.objects.update(criado_em=timezone.now() - timedelta(days=31))
    despesas = Despesa.objects.count()
    limpar_vencidos()
    assert not LoteImportacao.objects.exists()
    assert Despesa.objects.count() == despesas
    LoteImportacao.objects.create(
        usuario=ana, nome="a.csv", formato="csv", resumo="x", estado="importado"
    )
    LoteImportacao.objects.update(criado_em=timezone.now() - timedelta(days=99))
    limpar_vencidos()
    assert LoteImportacao.objects.count() == 1


def test_exportacao_nao_grava_arquivo_aberto_em_disco():
    codigo = Path("apps/privacidade/exportar.py").read_text(encoding="utf-8")
    assert "tempfile" not in codigo
    assert ".write_bytes" not in codigo
