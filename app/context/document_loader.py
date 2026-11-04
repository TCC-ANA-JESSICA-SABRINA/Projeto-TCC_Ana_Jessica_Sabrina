from pathlib import Path

DOCS_DIR = Path(__file__).parent / "docs"

DOCUMENTOS = [
    "README.md",
    "arquitetura.md",
    "funcionalidades.md",
    "api-endpoints.md",
    "regras-de-negocio.md",
    "modelo-de-dados.md",
    "fluxos-do-sistema.md",
    "validacoes-e-erros.md",
]


def carregar_contexto_javal() -> str:
    """
    Carrega a documentação do JAVAL utilizada como contexto
    pelas estratégias single-shot e agentic.

    Returns:
        str: conteúdo consolidado dos arquivos Markdown.
    """

    partes = []

    for nome_arquivo in DOCUMENTOS:
        caminho = DOCS_DIR / nome_arquivo

        if not caminho.exists():
            raise FileNotFoundError(
                f"Documento obrigatório não encontrado: {caminho}"
            )

        conteudo = caminho.read_text(encoding="utf-8").strip()

        partes.append(
            f"""
==================================================
DOCUMENTO: {nome_arquivo}
==================================================

{conteudo}
"""
        )

    return "\n".join(partes)