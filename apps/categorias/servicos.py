from apps.categorias.models import Categoria, Natureza

INICIAIS = {
    Natureza.DESPESA: [
        ("Moradia", True), ("Água", True), ("Energia", True), ("Internet e telefone", True),
        ("Alimentação", True), ("Saúde e medicamentos", True), ("Transporte e combustível", True),
        ("Educação", False), ("Academia", False), ("Assinaturas", False), ("Lazer", False),
        ("Compras domésticas", False), ("Presentes", False), ("Manutenção e consertos", False),
        ("Outras despesas", False),
    ],
    Natureza.RECEITA: [
        ("Salário", False), ("Trabalho extra", False), ("Vendas", False),
        ("Outras receitas", False),
    ],
}  # fmt: skip


def criar_iniciais(usuario) -> None:
    """Ponto de partida editável. Não repete se o usuário já tiver categorias."""
    if Categoria.objects.do_usuario(usuario).exists():
        return
    Categoria.objects.bulk_create(
        Categoria(usuario=usuario, natureza=natureza, nome=nome, essencial=essencial)
        for natureza, itens in INICIAIS.items()
        for nome, essencial in itens
    )
