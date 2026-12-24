"""Cópias de segurança: cifra, restauração de verdade, retenção e telas."""

import io
from datetime import datetime, timedelta

import pytest
from django.db import connection, connections

from apps.contas.models import Sessao
from apps.copias import gerar, pastas, restaurar, rotina
from apps.copias.envelope import BLOCO, ChaveErrada, Cifrador, CopiaInvalida, decifrar
from apps.despesas.models import Despesa
from scripts import banco
from tests.apoio import nova_despesa, saldo
from tests.conftest import criar_usuario, entrar
from tests.copias_apoio import CHAVE
from tests.povoar import povoar

OUTRA = "BBCD-EFGH-IJKL-MNOP-QRST-UVWX-YZ23-4567"


def cifrar(dados: bytes) -> bytes:
    destino = io.BytesIO()
    cifrador = Cifrador(destino, CHAVE)
    cifrador.escrever(dados)
    cifrador.encerrar()
    return destino.getvalue()


def ler(arquivo: bytes, chave: str = CHAVE) -> bytes:
    return b"".join(decifrar(io.BytesIO(arquivo), chave))


@pytest.mark.parametrize("tamanho", [0, 1, BLOCO - 1, BLOCO, BLOCO + 1, 3 * BLOCO])
def test_cifra_e_devolve_igual(tamanho):
    dados = (b"saldo ficticio " * (tamanho // 15 + 1))[:tamanho]
    cifrado = cifrar(dados)
    assert ler(cifrado) == dados
    assert b"saldo ficticio" not in cifrado


def test_chave_pode_ser_digitada_de_outro_jeito():
    assert ler(cifrar(b"x"), CHAVE.lower().replace("-", " ")) == b"x"
    for ruim in ("", "curta", "1" * 32, OUTRA):
        with pytest.raises(ChaveErrada):
            ler(cifrar(b"x"), ruim)


def test_recusa_arquivo_alterado_cortado_trocado_ou_aumentado():
    dados = bytes(range(256)) * (3 * BLOCO // 256)
    bom = cifrar(dados)
    cabecalho, quadro = 34, 5 + BLOCO + 16
    blocos = [bom[cabecalho + i * quadro : cabecalho + (i + 1) * quadro] for i in range(3)]
    assert b"".join([bom[:cabecalho], *blocos]) == bom
    alterado = bytearray(bom)
    alterado[cabecalho + 5000] ^= 1
    falso_fim = bytearray(blocos[0])
    falso_fim[4] = 1  # diz que o primeiro bloco é o último
    ruins = {
        "alterado": bytes(alterado),
        "sem o último bloco": bom[:-quadro],
        "cortado no meio": bom[:-10],
        "blocos trocados": bom[:cabecalho] + blocos[1] + blocos[0] + blocos[2],
        "fim falso": bom[:cabecalho] + bytes(falso_fim),
        "conteúdo a mais": bom + b"x",
        "outro arquivo": b"qualquer coisa",
        "vazio": b"",
    }
    for nome, ruim in ruins.items():
        try:
            ler(ruim)
        except CopiaInvalida:
            continue
        pytest.fail(f"aceitou arquivo {nome}")


def copias_de(*datas: str) -> list[pastas.Copia]:
    todas = [datetime.fromisoformat(d) for d in datas]
    return [pastas.Copia(banco.RAIZ / f"{d:%Y%m%d%H%M}", d) for d in sorted(todas, reverse=True)]


def test_retencao_guarda_recentes_dias_e_meses():
    muitas = copias_de(
        "2026-12-23 15:00", "2026-12-23 14:00", "2026-12-23 13:00", "2026-12-23 12:00",
        "2026-12-22 10:00", "2026-12-22 09:00", "2026-12-21 10:00", "2026-11-30 10:00",
        "2026-11-02 10:00", "2026-10-05 10:00", "2026-09-05 10:00",
    )  # fmt: skip
    fora = {f"{c.quando:%m-%d %H}" for c in pastas.vencidas(muitas, dias=2, meses=3)}
    assert fora == {"12-23 12", "12-22 09", "12-21 10", "11-02 10", "09-05 10"}
    assert pastas.vencidas(copias_de("2020-01-01 10:00"), 0, 0) == []


@pytest.fixture
def ana_completa(banco_real):
    ana = criar_usuario("Ana")
    povoar(ana, entrar()[0])
    return ana


def test_copia_restaura_identica_com_comprovantes(administrador, pasta, ana_completa):
    copia = rotina.copiar("teste")
    bruto = copia.caminho.read_bytes()
    assert ana_completa.email.encode() not in bruto
    assert b"PGDMP" not in bruto  # o começo de todo dump aberto
    assert [p.name for p in pasta.iterdir() if p.suffix == ".parcial"] == []

    resultado = restaurar.testar("teste")
    assert resultado["ok"]
    assert resultado["linhas"] > 50
    estado = pastas.ler_estado("teste")
    assert estado["teste"]["ok"]
    assert "erro" not in estado
    bancos = banco.sql("SELECT datname FROM pg_database").splitlines()
    assert "financeiro_teste_ensaio" not in bancos

    # A cópia é de um instante: o que muda depois não entra nela.
    manifesto = gerar.conferir(copia.caminho, CHAVE)
    assert manifesto["tabelas"]["despesa"][0] == Despesa.objects.count()
    assert "sessao" not in manifesto["tabelas"]


def test_restaurado_diferente_ou_alterado_e_recusado(administrador, pasta, ana_completa,
                                                     monkeypatch):  # fmt: skip
    copia = gerar.fazer("teste")
    original = copia.caminho.read_bytes()
    copia.caminho.write_bytes(original[:-200])
    with pytest.raises(CopiaInvalida):
        restaurar.testar("teste")
    assert pastas.ler_estado("teste")["teste"]["ok"] is False
    copia.caminho.write_bytes(original)
    certo = restaurar.resumir
    monkeypatch.setattr(restaurar, "resumir", lambda c: certo(c) | {"despesa": [0, "x"]})
    with pytest.raises(CopiaInvalida, match="não é igual"):
        restaurar.testar("teste")
    assert "financeiro_teste_ensaio" not in banco.sql("SELECT datname FROM pg_database")


def test_troca_guarda_o_banco_atual_e_mantem_permissoes(administrador, pasta, ana_completa):
    """O percurso inteiro da recuperação, com o banco de teste desta parte da suíte."""
    copia = gerar.fazer("teste")
    esperado, segredos = saldo(ana_completa), pastas.ler_segredos("teste")
    Despesa.objects.filter(descricao="Energia").update(descricao="Mudou depois")
    pastas.gravar_segredos("teste", FIN_CHAVE_SECRETA="outra", FIN_CHAVE_COPIAS=OUTRA)
    novo = datetime.now() + timedelta(seconds=2)
    copia.caminho.rename(pasta / pastas.novo_nome("teste", novo))
    connections.close_all()
    antigo = restaurar.substituir("teste", pasta / pastas.novo_nome("teste", novo), CHAVE)
    try:
        assert restaurar.bancos_antigos("teste") == [antigo]
        assert saldo(ana_completa) == esperado
        assert not Despesa.objects.filter(descricao="Mudou depois").exists()
        assert not Sessao.objects.exists()
        assert entrar()[1].status_code == 302  # a senha da cópia vale
        with connection.cursor() as c:
            c.execute(
                "SELECT has_table_privilege('auditoria_evento', 'DELETE'), "
                "has_table_privilege('movimento_caixa', 'UPDATE'), "
                "has_table_privilege('despesa', 'UPDATE'), "
                "has_schema_privilege('public', 'CREATE'), "
                "has_function_privilege('public', 'excluir_conta(bigint)', 'EXECUTE'), "
                "has_function_privilege('excluir_conta(bigint)', 'EXECUTE')"
            )
            assert c.fetchone() == (False, False, True, False, False, True)
        # As chaves voltam com os dados; as anteriores ficam guardadas ao lado.
        assert pastas.ler_segredos("teste") == segredos
        assert len(list(banco.SEGREDOS.glob("teste.antes-*.env"))) == 1
        with gerar.conectar("teste", antigo) as c:
            c.execute("SET default_transaction_read_only = on")
            linha = c.execute("SELECT count(*) FROM despesa WHERE descricao = 'Mudou depois'")
            assert linha.fetchone()[0] >= 1
    finally:
        connections.close_all()
        restaurar.apagar_bancos_antigos("teste")
    assert restaurar.bancos_antigos("teste") == []


def test_automatico_so_copia_quando_algo_muda(administrador, pasta, banco_real):
    rotina.automatico("teste", ao_abrir=True)
    assert pastas.listar("teste") == []  # sem conta, não há o que copiar
    ana = criar_usuario("Ana")
    rotina.automatico("teste")
    assert len(pastas.listar("teste")) == 1
    assert pastas.ler_estado("teste")["teste"]["ok"]
    rotina.automatico("teste", ao_abrir=True)
    assert len(pastas.listar("teste")) == 1
    nova_despesa(ana)
    rotina.automatico("teste")  # mudou, mas a última tem menos de uma hora
    assert len(pastas.listar("teste")) == 1
    ultima = pastas.ler_estado("teste")["ultima"]
    antiga = (datetime.now() - timedelta(hours=2)).isoformat(timespec="seconds")
    pastas.anotar("teste", ultima=ultima | {"quando": antiga})
    primeira = pastas.listar("teste")[0]
    primeira.caminho.rename(pasta / pastas.novo_nome("teste", datetime.fromisoformat(antiga)))
    rotina.automatico("teste")
    assert len(pastas.listar("teste")) == 2


def test_falha_automatica_fica_anotada_e_some_quando_resolve(pasta, banco_real, monkeypatch):
    criar_usuario("Ana")
    monkeypatch.setattr(pastas, "espaco_livre", lambda onde: 0)
    rotina.automatico("teste")
    assert "Falta espaço" in pastas.ler_estado("teste")["erro"]["texto"]
    assert pastas.listar("teste") == []


def test_destino_de_fora_recebe_copia_e_avisa_quando_falta(pasta, banco_real, tmp_path):
    criar_usuario("Ana")
    fora = tmp_path / "pendrive"
    pastas.gravar_segredos("teste", FIN_COPIAS_DESTINO=str(fora))
    copia = rotina.copiar("teste")
    assert "não estava disponível" in pastas.ler_estado("teste")["fora_erro"]["texto"]
    fora.mkdir()
    gerar.enviar_para_fora("teste", copia, 14, 6)
    assert (fora / copia.nome).read_bytes() == copia.caminho.read_bytes()
    estado = pastas.ler_estado("teste")
    assert "fora_erro" not in estado
    assert estado["fora"]["arquivo"] == copia.nome


def test_apagar_tudo_remove_so_as_copias(administrador, pasta, banco_real, tmp_path):
    criar_usuario("Ana")
    fora = tmp_path / "pendrive"
    fora.mkdir()
    (fora / "foto.jpg").write_bytes(b"x")
    pastas.gravar_segredos("teste", FIN_COPIAS_DESTINO=str(fora))
    rotina.copiar("teste")
    rotina.apagar_tudo("teste")
    assert pastas.listar("teste") == []
    assert [p.name for p in fora.iterdir()] == ["foto.jpg"]


def test_apagar_tudo_avisa_quando_o_destino_esta_desconectado(administrador, pasta, banco_real):
    criar_usuario("Ana")
    rotina.copiar("teste")
    pastas.gravar_segredos("teste", FIN_COPIAS_DESTINO=str(pasta / "ausente"))
    with pytest.raises(gerar.FalhaNaCopia, match="continuam lá"):
        rotina.apagar_tudo("teste")
    assert pastas.listar("teste") == []


def test_banco_desligado_explica_em_vez_de_quebrar(administrador, monkeypatch):
    """O Windows escreve este erro com acentos fora do UTF-8."""
    monkeypatch.setattr(banco, "PORTA", "5999")
    with pytest.raises(SystemExit, match="Falha no banco postgres"):
        banco.sql("SELECT 1")
