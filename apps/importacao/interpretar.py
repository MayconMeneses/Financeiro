"""Transforma texto em data e valor, pelo formato que a pessoa confirmou. Funções puras."""

import re
import unicodedata
from collections.abc import Sequence
from datetime import date

from apps.dominio.dinheiro import MAXIMO

DATAS = {"dma": "dia/mês/ano", "mda": "mês/dia/ano", "amd": "ano-mês-dia"}
_DATA = re.compile(r"^(\d{1,4})[/.\-](\d{1,2})(?:[/.\-](\d{1,4}))?(?:[ T].*)?$")
_NUMERO = {
    "virgula": re.compile(r"^(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{1,2}))?$"),
    "ponto": re.compile(r"^(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d{1,2}))?$"),
}
NOMES = {
    "data": ("data", "date", "dt"),
    "descricao": (
        "descri", "histor", "lancamento", "estabelecimento", "title", "titulo", "detalhe",
    ),
    "entrada": ("credito", "entrada"),
    "saida": ("debito", "saida"),
    "valor": ("valor", "amount", "quantia", "montante"),
}  # fmt: skip


def simples(texto: str) -> str:
    """Sem acento, em minúsculas e com espaços normais, para comparar."""
    sem = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return " ".join(sem.lower().split())


def ler_data(texto: str, ordem: str, ano: int | None = None) -> date:
    achado = _DATA.match(texto.strip())
    if not achado:
        raise ValueError("Data não reconhecida.")
    a, b, c = achado.groups()
    if len(a) == 4:  # começa pelo ano: não há dúvida
        partes = (a, b, c or "")
    elif ordem == "amd":
        raise ValueError("A data não começa pelo ano.")
    else:
        if c is None and ano is None:
            raise ValueError("A data está sem o ano.")
        partes = (c or str(ano), *((b, a) if ordem == "dma" else (a, b)))
    try:
        numero_do_ano, mes, dia = (int(p) for p in partes)
        return date(numero_do_ano + 2000 if numero_do_ano < 100 else numero_do_ano, mes, dia)
    except ValueError as erro:
        raise ValueError("Data que não existe.") from erro


def ler_valor(texto: str, decimal: str) -> int:
    """Centavos com sinal. Aceita R$, parênteses, sinal no fim e as marcas D e C."""
    limpo = re.sub(r"R\$|\s", "", texto).upper()
    negativo = limpo.startswith("(") and limpo.endswith(")")
    limpo = limpo.strip("()")
    if limpo.endswith(("D", "C")):
        negativo = negativo or limpo.endswith("D")
        limpo = limpo[:-1]
    if "-" in (limpo[:1], limpo[-1:]):
        negativo = True
    achado = _NUMERO[decimal].match(re.sub(r"^[+-]|[+-]$", "", limpo))
    if not achado:
        raise ValueError("Valor não reconhecido.")
    centavos = int(re.sub(r"[.,]", "", achado[1])) * 100 + int((achado[2] or "0").ljust(2, "0"))
    if centavos > MAXIMO:
        raise ValueError("O valor é maior que o permitido.")
    return -centavos if negativo else centavos


def _serve(funcao, *argumentos) -> bool:
    try:
        funcao(*argumentos)
    except ValueError:
        return False
    return True


def _ordem(textos: list[str]) -> tuple[str, bool]:
    """03/04 serve em dois formatos: nesse caso fica em branco, para a pessoa dizer."""
    datas = [t for t in textos if any(_serve(ler_data, t, o, 2024) for o in DATAS)]
    falta_ano = any(re.fullmatch(r"\d{1,2}[/.\-]\d{1,2}", t.strip()) for t in datas)
    if datas and all(re.match(r"\d{4}", t) for t in datas):
        return "amd", False
    ordens = [
        o for o in ("dma", "mda") if datas and all(_serve(ler_data, t, o, 2024) for t in datas)
    ]
    return (ordens[0] if len(ordens) == 1 else ""), falta_ano


def sugerir(linhas: Sequence[Sequence[str]], *, cartao: bool) -> dict:
    """Um ponto de partida para a tela de colunas. Quem confirma é a pessoa."""
    cabecalho = 0
    achadas: dict[str, int] = {}
    for n, linha in enumerate(linhas[:30], 1):
        colunas: dict[str, int] = {}
        for i, celula in enumerate(linha):
            for campo, pedacos in NOMES.items():
                livre = campo not in colunas and i not in colunas.values()
                if livre and simples(celula).startswith(pedacos):
                    colunas[campo] = i
        if len(colunas) >= 2 and len(colunas) > len(achadas):
            cabecalho, achadas = n, colunas
    corpo = linhas[cabecalho : cabecalho + 200]
    mapa: dict = {"cabecalho": cabecalho, **achadas}
    if "valor" in mapa:
        mapa.pop("entrada", None)
        mapa.pop("saida", None)
    mapa["ordem"], mapa["falta_ano"] = (
        _ordem([linha[mapa["data"]] for linha in corpo]) if "data" in mapa else ("", False)
    )
    coluna = mapa.get("valor", mapa.get("saida", mapa.get("entrada")))
    valores = [linha[coluna] for linha in corpo if linha[coluna]] if coluna is not None else []
    certos = {d: sum(_serve(ler_valor, v, d) for v in valores) for d in _NUMERO}
    mapa["decimal"] = "ponto" if certos["ponto"] > certos["virgula"] else "virgula"
    lidos = [
        ler_valor(v, mapa["decimal"]) for v in valores if _serve(ler_valor, v, mapa["decimal"])
    ]
    positivos = sum(v > 0 for v in lidos)
    if cartao:
        mapa["sinal"] = "positivo" if positivos * 2 > len(lidos) else "negativo"
    else:  # sem os dois sinais, não dá para saber se é entrada ou saída
        mapa["sinal"] = "negativo" if 0 < positivos < len(lidos) else ""
    return mapa
