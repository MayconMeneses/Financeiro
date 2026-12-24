"""Várias contas no mesmo sistema: nada de uma aparece nem é alterado pela outra."""

import re
from datetime import timedelta

import pytest
from django.db import DatabaseError, connection, connections, transaction
from django.test import Client
from django.utils import timezone

from apps.auditoria.models import Evento
from apps.comprovantes import servicos as comprovantes
from apps.contas import convites
from apps.contas.models import Convite, Usuario
from apps.nucleo.isolamento import como_usuario
from apps.nucleo.management.commands.migrar import SEM_ISOLAMENTO, tabelas_com_dono
from apps.privacidade import exportar
from tests.conftest import SENHA, entrar
from tests.isolamento_apoio import regras_reais
from tests.povoar import povoar
from tests.test_isolamento import PUBLICAS

pytestmark = pytest.mark.django_db(databases=["default", "dono"])
CADASTRO = {"nome": "Caio", "email": "caio@exemplo.test", "senha": SENHA, "senha_repetida": SENHA}


@pytest.fixture
def duas(ana, bruno):
    """As duas contas com registros em todas as áreas."""
    povoar(ana, entrar()[0])
    povoar(bruno, entrar(email="bruno@exemplo.test")[0])
    return ana, bruno


def tabelas() -> list[str]:
    with connection.cursor() as c:
        return tabelas_com_dono(c)


def contar(tabela: str, dono=None) -> int:
    filtro = f" WHERE usuario_id = {dono.pk}" if dono else ""
    with connection.cursor() as c:
        c.execute(f'SELECT count(*) FROM "{tabela}"{filtro}')  # noqa: S608
        return c.fetchone()[0]


def test_toda_tabela_com_dono_tem_a_regra_no_banco():
    assert SEM_ISOLAMENTO == ("sessao",)
    with connections["dono"].cursor() as c:
        nomes = tabelas_com_dono(c)
        c.execute(
            "SELECT tablename FROM pg_policies JOIN pg_class ON relname = tablename "
            "WHERE policyname = 'so_do_dono' AND relrowsecurity ORDER BY 1"
        )
        assert [n for (n,) in c.fetchall()] == nomes
        c.execute(
            "SELECT rolbypassrls OR rolsuper FROM pg_roles WHERE rolname = %s",
            [connection.settings_dict["USER"]],
        )
        assert c.fetchone() == (False,)
    assert len(nomes) >= 25


def test_consulta_sem_filtro_so_ve_a_propria_conta(duas):
    ana, bruno = duas
    preenchidas = 0
    for tabela in tabelas():
        dela, dele = contar(tabela, ana), contar(tabela, bruno)
        preenchidas += bool(dela and dele)
        with regras_reais():
            with como_usuario(ana.pk):
                assert contar(tabela) == dela, tabela
                assert contar(tabela, bruno) == 0, tabela
            with como_usuario(bruno.pk):
                assert contar(tabela) == dele, tabela
            if tabela != "auditoria_evento":
                assert contar(tabela) == 0, tabela  # sem conta definida, nada aparece
    assert preenchidas >= 20


def test_gravar_apagar_ou_doar_registro_de_outra_conta_e_recusado(duas):
    ana, bruno = duas
    with regras_reais(), como_usuario(ana.pk):
        with connection.cursor() as c:
            c.execute("UPDATE despesa SET descricao = 'x' WHERE usuario_id = %s", [bruno.pk])
            assert c.rowcount == 0
            c.execute("DELETE FROM codigo_recuperacao WHERE usuario_id = %s", [bruno.pk])
            assert c.rowcount == 0
        for comando in (
            "UPDATE despesa SET usuario_id = %s",
            "INSERT INTO chave_operacao (usuario_id, chave, criada_em) "
            "VALUES (%s, gen_random_uuid(), now())",
        ):
            with (
                pytest.raises(DatabaseError, match="row-level security|segurança"),
                transaction.atomic(),
                connection.cursor() as c,
            ):
                c.execute(comando, [bruno.pk])


def test_excluir_conta_so_aceita_o_titular(ana, bruno):
    with (
        pytest.raises(DatabaseError, match="titular"),
        como_usuario(ana.pk),
        connection.cursor() as c,
    ):
        c.execute("SELECT excluir_conta(%s)", [bruno.pk])
    assert Usuario.objects.filter(pk=bruno.pk).exists()


def rotas_com_numero():
    from django.urls import get_resolver

    for grupo in get_resolver().url_patterns:
        for rota in grupo.url_patterns:
            nome = f"{grupo.namespace}:{rota.name}"
            if nome not in PUBLICAS and rota.pattern.converters:
                yield nome, "/" + str(grupo.pattern) + str(rota.pattern)


def test_nenhuma_tela_abre_registro_de_outra_conta(duas):
    """Percorre toda rota com número usando os números reais do Bruno, com o acesso da Ana."""
    ana, bruno = duas
    numeros = set()
    for tabela in tabelas():
        coluna = "comprovante_id" if tabela == "comprovante_conteudo" else "id"
        with connection.cursor() as c:
            c.execute(f'SELECT "{coluna}", usuario_id FROM "{tabela}"')  # noqa: S608
            linhas = c.fetchall()
        dela = {pk for pk, dono in linhas if dono == ana.pk}
        numeros |= set(sorted({pk for pk, dono in linhas if dono == bruno.pk} - dela)[:2])
    antes = {t: contar(t, bruno) for t in tabelas()}
    marca = "Segredo do Bruno"
    with connections["default"].cursor() as c:
        c.execute("UPDATE despesa SET descricao = %s WHERE usuario_id = %s", [marca, bruno.pk])
        c.execute("UPDATE cartao SET nome = %s || id WHERE usuario_id = %s", [marca, bruno.pk])
    cliente = entrar()[0]
    testadas = 0
    for nome, molde in rotas_com_numero():
        if "<str" in molde or "<slug" in molde or "<date" in molde:
            continue
        for numero in sorted(numeros):
            url = re.sub(r"<int:\w+>", str(numero), molde)
            if "<" in url:
                break
            r = cliente.get(url)
            corpo = b"".join(r.streaming_content) if r.streaming else r.content
            assert marca not in corpo.decode("utf-8", "replace"), f"{nome} {url}"
            assert cliente.post(url, {}).status_code != 500, f"{nome} {url}"
            testadas += 1
    assert testadas > 200
    assert {t: contar(t, bruno) for t in tabelas()} == antes


def test_mesma_conexao_nao_leva_a_conta_para_o_proximo_pedido(duas):
    ana, bruno = duas
    dela, dele = entrar()[0], entrar(email="bruno@exemplo.test")[0]
    connection.cursor().execute(
        "UPDATE despesa SET descricao = 'Só do Bruno' WHERE usuario_id = %s", [bruno.pk]
    )
    for _ in range(3):
        assert "Só do Bruno" in dele.get("/despesas/").content.decode()
        assert "Só do Bruno" not in dela.get("/despesas/").content.decode()
        assert Client().get("/despesas/").status_code == 302
        with connection.cursor() as c:
            c.execute("SELECT current_setting('fin.usuario', true)")
            assert c.fetchone() == ("",)


def test_mesmo_sem_filtro_na_consulta_a_tela_nao_vaza(duas, monkeypatch):
    """Simula o erro de programação que a regra do banco existe para conter."""
    from apps.nucleo.dono import ConsultaDoUsuario

    _, bruno = duas
    connection.cursor().execute(
        "UPDATE despesa SET descricao = 'Só do Bruno' WHERE usuario_id = %s", [bruno.pk]
    )
    cliente = entrar()[0]
    monkeypatch.setattr(ConsultaDoUsuario, "do_usuario", lambda self, usuario: self.all())
    r = cliente.get("/despesas/")
    assert r.status_code == 200
    assert "Só do Bruno" not in r.content.decode()


def test_exportacao_tem_os_dados_da_conta_e_so_dela(duas):
    ana, bruno = duas
    with regras_reais():
        assert sum(map(len, exportar.gerar(ana))) > 2_000
    r = entrar()[0].post("/conta/dados/baixar/", {"exportar-senha_atual": SENHA})
    import io
    import zipfile

    pacote = zipfile.ZipFile(io.BytesIO(b"".join(r.streaming_content)))
    despesas = pacote.read("planilhas/despesa.csv").decode("utf-8-sig").splitlines()
    assert len(despesas) == contar("despesa", ana) + 1 > 1
    assert "bruno@exemplo.test" not in "".join(
        pacote.read(n).decode("utf-8", "replace") for n in pacote.namelist()
    )


# --- Convites e quem administra ---


def convidar(cliente) -> str:
    return cliente.post("/conta/convites/", {"para": "Caio"}).context["codigo"]


def test_convite_cria_uma_conta_comum_e_so_uma(cliente_ana):
    codigo = convidar(cliente_ana)
    assert codigo not in cliente_ana.get("/conta/convites/").content.decode()
    novo = Client()
    r = novo.post("/conta/cadastrar/", CADASTRO | {"convite": codigo.lower()})
    assert len(r.context["codigos"]) == 8
    assert not Usuario.objects.get(email="caio@exemplo.test").administrador
    r = Client().post("/conta/cadastrar/", CADASTRO | {"convite": codigo, "email": "d@x.test"})
    assert r.context["form"].errors["convite"]
    assert Usuario.objects.count() == 2
    for url in ("/conta/convites/", "/copias/"):
        assert novo.get(url).status_code == 404
        assert url not in novo.get("/conta/seguranca/").content.decode()


def test_convite_vencido_cancelado_ou_inventado_nao_vale(cliente_ana):
    vencido, cancelado = convidar(cliente_ana), convidar(cliente_ana)
    ultimo, primeiro = Convite.objects.all()
    Convite.objects.filter(pk=primeiro.pk).update(expira_em=timezone.now() - timedelta(minutes=1))
    assert cliente_ana.post(f"/conta/convites/{ultimo.pk}/cancelar/").status_code == 302
    for codigo in (vencido, cancelado, "AAAA-BBBB-CCCC-DDDD", ""):
        r = Client().post("/conta/cadastrar/", CADASTRO | {"convite": codigo})
        assert r.context["form"].errors["convite"], codigo
    assert Usuario.objects.count() == 1


def test_adivinhar_convite_tem_limite(ana):
    dados = CADASTRO | {"convite": "AAAA-BBBB-CCCC-DDDD"}
    respostas = [Client().post("/conta/cadastrar/", dados).status_code for _ in range(6)]
    assert respostas == [200] * 5 + [429]


def test_email_repetido_nao_gasta_o_convite(cliente_ana):
    codigo = convidar(cliente_ana)
    dados = CADASTRO | {"convite": codigo, "email": " ANA@exemplo.test "}
    r = Client().post("/conta/cadastrar/", dados)
    assert r.context["form"].errors["email"]
    assert convites.valido(codigo)


def test_sem_convite_valido_nao_revela_quem_tem_conta(ana):
    r = Client().post("/conta/cadastrar/", CADASTRO | {"convite": "X", "email": ana.email})
    assert "email" not in r.context["form"].errors


def test_quem_administra_nao_sai_deixando_outras_contas(cliente_ana, ana, bruno):
    dados = {"excluir-senha_atual": SENHA, "excluir-confirmacao": "EXCLUIR"}
    assert cliente_ana.post("/conta/dados/excluir/", dados).status_code == 409
    assert Usuario.objects.filter(pk=ana.pk).exists()


def test_poder_sobre_as_copias_nunca_passa_para_outra_conta(ana, bruno):
    Usuario.objects.filter(pk=ana.pk).update(administrador=False)
    cliente = entrar(email="bruno@exemplo.test")[0]
    assert cliente.get("/copias/").status_code == 404
    assert "excluir-apagar_copias" not in cliente.get("/conta/dados/").content.decode()


def test_com_mais_de_uma_conta_a_chave_nao_sai_pela_tela(cliente_ana, bruno, pasta):
    assert cliente_ana.post("/copias/chave/", {"chave-senha_atual": SENHA}).status_code == 404
    assert "scripts/copia.py chave" in cliente_ana.get("/copias/").content.decode()


def test_eventos_sem_conta_nao_aparecem_para_ninguem(cliente_ana, ana):
    Client().post("/conta/entrar/", {"email": "x@x.test", "senha": "errada"})
    assert Evento.objects.filter(usuario=None).exists()
    with regras_reais(), como_usuario(ana.pk):
        assert not Evento.objects.filter(usuario=None).exists()


def test_comprovantes_tem_limite_por_conta(ana, monkeypatch):
    from apps.caixa.servicos import OperacaoInvalida
    from tests.apoio import nova_despesa

    monkeypatch.setattr(comprovantes, "COTA", 20)
    with pytest.raises(OperacaoInvalida, match="200 MB"):
        comprovantes.anexar(
            ana, "despesa", nova_despesa(ana), "a.pdf", b"%PDF-1.7 " + b"x" * 30, "127.0.0.1"
        )
