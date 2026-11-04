"""Configuração centralizada: IDs de modelos, preços e parâmetros do experimento.

ATENÇÃO — preços: os valores abaixo são referências documentadas publicamente
em novembro de 2026. Confirme os preços vigentes antes de interpretar resultados
de custo como definitivos. Não altere esta constante para contornar falhas de
autenticação; use as variáveis de ambiente corretas.

ATENÇÃO — modelo Gemini: o modelo "Gemini 3.8 Flash" aprovado pelo orientador
não corresponde a nenhum ID oficial conhecido na API do Google até novembro de 2026.
O ID "gemini-2.0-flash" é o modelo Flash atual mais próximo. VERIFIQUE em
https://ai.google.dev/gemini-api/docs/models ANTES das execuções oficiais.
"""

import os
from decimal import Decimal

# IDs de modelo por provedor.
# Anthropic: https://docs.anthropic.com/en/docs/about-claude/models
# Google:    https://ai.google.dev/gemini-api/docs/models
#
# ATENÇÃO: o modelo "Gemini 3.8 Flash" aprovado pelo orientador pode corresponder
# a um ID diferente de "gemini-2.0-flash". Confirme o ID exato antes do experimento.
MODELOS: dict[str, str] = {
    "anthropic": "claude-sonnet-5-5",
    "gemini": "gemini-2.0-flash",   # VERIFICAR: orientador aprovou "Gemini 3.8 Flash"
}

# Nível de esforço configurado para o experimento (medium = aprovado pelo orientador).
ESFORCO: str = "medium"

# Preços por token individual em USD (= preço por milhão / 1_000_000).
# Fonte: documentação dos provedores (nov/2026). Moeda: USD.
# claude-sonnet-5-5: https://docs.anthropic.com/en/docs/about-claude/models
# gemini-2.0-flash:  https://ai.google.dev/gemini-api/docs/pricing
PRECOS: dict[str, dict] = {
    "claude-sonnet-5-5": {
        "entrada_por_token": Decimal("0.000002"),    # $2.00 / 1M tokens entrada
        "saida_por_token":   Decimal("0.00001"),     # $10.00 / 1M tokens saída
        "moeda": "USD",
        "fonte": "https://docs.anthropic.com/en/docs/about-claude/models (nov/2026)",
    },
    # ATENÇÃO: confirme o ID exato do modelo Gemini e os preços antes do experimento.
    "gemini-2.0-flash": {
        "entrada_por_token": Decimal("0.0000001"),   # $0.10 / 1M tokens entrada
        "saida_por_token":   Decimal("0.0000004"),   # $0.40 / 1M tokens saída
        "moeda": "USD",
        "fonte": "https://ai.google.dev/gemini-api/docs/pricing (nov/2026) — VERIFICAR",
    },
}

# Timeout para execução de testes gerados (segundos).
EXECUTOR_TIMEOUT_SEGUNDOS: int = 30

# Número máximo de iterações da estratégia agentic.
AGENTIC_MAX_ITERATIONS: int = 3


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
