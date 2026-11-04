"""Configuração centralizada: IDs de modelos, preços e parâmetros do experimento.

ATENÇÃO — preços: os valores abaixo são referências documentadas publicamente
em outubro de 2025. Confirme os preços vigentes antes de interpretar resultados
de custo como definitivos. Não altere esta constante para contornar falhas de
autenticação; use as variáveis de ambiente corretas.
"""

import os
from decimal import Decimal

# IDs de modelo por provedor.
# Anthropic: https://docs.anthropic.com/en/docs/about-claude/models
# Google:    https://ai.google.dev/gemini-api/docs/models
MODELOS: dict[str, str] = {
    "anthropic": "claude-haiku-4-5-20251001",
    "gemini": "gemini-1.5-flash",
}

# Preços por token individual em USD (= preço por milhão / 1_000_000).
# Fonte: documentação dos provedores (out/2025). Moeda: USD.
PRECOS: dict[str, dict] = {
    "claude-haiku-4-5-20251001": {
        "entrada_por_token": Decimal("0.0000008"),   # $0.80 / 1M tokens entrada
        "saida_por_token":   Decimal("0.000004"),    # $4.00 / 1M tokens saída
        "moeda": "USD",
    },
    "gemini-1.5-flash": {
        "entrada_por_token": Decimal("0.00000035"),  # $0.35 / 1M tokens entrada (≤128K ctx)
        "saida_por_token":   Decimal("0.00000105"),  # $1.05 / 1M tokens saída  (≤128K ctx)
        "moeda": "USD",
    },
}

# Timeout para execução de testes gerados (segundos).
EXECUTOR_TIMEOUT_SEGUNDOS: int = 30

# Número máximo de iterações da estratégia agentic.
AGENTIC_MAX_ITERATIONS: int = 3

# Repetições independentes por combinação tarefa/modelo/estratégia.
NUM_REPETICOES: int = 3


def obter_chave_api(provedor: str) -> str:
    """Lê chave de API da variável de ambiente. Levanta RuntimeError se ausente."""
    variaveis = {
        "anthropic": "ANTHROPIC_API_KEY",
        "gemini": "GEMINI_API_KEY",
    }
    nome_var = variaveis.get(provedor)
    if nome_var is None:
        raise ValueError(f"Provedor desconhecido: {provedor!r}. Use 'anthropic' ou 'gemini'.")
    chave = os.environ.get(nome_var, "").strip()
    if not chave:
        raise RuntimeError(
            f"Variável de ambiente {nome_var} não configurada. "
            "Copie .env.example para .env e preencha a chave antes de executar."
        )
    return chave
