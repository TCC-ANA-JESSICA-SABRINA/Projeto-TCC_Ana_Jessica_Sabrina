"""Configuração centralizada: IDs de modelos, preços e parâmetros do experimento.

Preços são referências documentadas publicamente em novembro de 2026.
Confirme os preços vigentes antes de interpretar resultados de custo como definitivos.
Não altere esta constante para contornar falhas de autenticação; use as variáveis de
ambiente corretas.
"""

import os
from decimal import Decimal

# IDs de modelo por provedor.
# Anthropic: https://docs.anthropic.com/en/docs/about-claude/models
# Google:    https://ai.google.dev/gemini-api/docs/models/gemini-3.8-flash
MODELOS: dict[str, str] = {
    "anthropic": "claude-sonnet-5-5",
    "gemini": "gemini-3.8-flash",
}

# Nível de esforço configurado para o experimento (medium = aprovado pelo orientador).
ESFORCO: str = "medium"

# Preços por token individual em USD (= preço por milhão / 1_000_000).
# Fonte: documentação dos provedores (nov/2026). Moeda: USD.
# claude-sonnet-5-5:  https://docs.anthropic.com/en/docs/about-claude/models
# gemini-3.8-flash:   https://ai.google.dev/gemini-api/docs/pricing
#   Tarifa padrão vigente até 31/12/2026: entrada $0.75/1M, saída $3.75/1M.
#   Tokens de raciocínio (thinking) são faturados como saída pela Google.
PRECOS: dict[str, dict] = {
    "claude-sonnet-5-5": {
        "entrada_por_token": Decimal("0.000002"),      # $2.00 / 1M tokens entrada
        "saida_por_token":   Decimal("0.00001"),       # $10.00 / 1M tokens saída
        "moeda": "USD",
        "fonte": "https://docs.anthropic.com/en/docs/about-claude/models (nov/2026)",
    },
    "gemini-3.8-flash": {
        "entrada_por_token": Decimal("0.00000075"),    # $0.75 / 1M tokens entrada
        "saida_por_token":   Decimal("0.00000375"),    # $3.75 / 1M tokens saída (inclui thinking)
        "moeda": "USD",
        "fonte": "https://ai.google.dev/gemini-api/docs/pricing (nov/2026)",
    },
}

# Timeout para execução de testes gerados (segundos).
EXECUTOR_TIMEOUT_SEGUNDOS: int = 30

# ---------------------------------------------------------------------------
# Timeout da API Gemini
# ---------------------------------------------------------------------------

# ATENÇÃO: HttpOptions.timeout do SDK google-genai é em MILISSEGUNDOS.
# 300 segundos = 300_000 ms — valor mínimo recomendado para prompts com ~55k tokens.
GEMINI_TIMEOUT_MS: int = 300_000

# Número máximo de iterações da estratégia agentic.
AGENTIC_MAX_ITERATIONS: int = 3

# Repetições independentes por combinação tarefa/modelo/estratégia.
NUM_REPETICOES: int = 3

# ---------------------------------------------------------------------------
# Controles de consumo
# ---------------------------------------------------------------------------

# Máximo de tokens de saída por chamada à LLM.
# Reduzir este valor diminui custo e latência; aumentar pode melhorar testes complexos.
MAX_OUTPUT_TOKENS: int = 16_000

# Limite de custo (USD) por lote de execuções antes de pedir confirmação.
CUSTO_LIMITE_LOTE_USD: Decimal = Decimal("5.00")

# Número máximo de tentativas automáticas em caso de erro de API.
# Anthropic usa este valor diretamente; Gemini usa tenacity internamente
# (503/UNAVAILABLE → retenta até 3× por padrão; controle manual via esta constante).
API_MAX_RETRIES: int = 1

# ---------------------------------------------------------------------------
# Rate limits Gemini (configuráveis — NÃO assumir como limites reais da conta)
# ---------------------------------------------------------------------------
# Estes valores são DESCONHECIDOS até verificação na conta Google AI Studio.
# Defina-os antes de iniciar o lote oficial conforme os limites reais da sua conta.
# None = sem controle preventivo (a aplicação reagirá ao 429 da API, não prevenirá).
#
# Referência para contas pagas: https://ai.google.dev/gemini-api/docs/rate-limits
# Conta Free Tier (padrão): RPM=15, TPM=1_000_000, RPD=1_500 — confirme antes de usar.
GEMINI_LIMITE_RPM: int | None = None   # requisições por minuto (None = não controlar)
GEMINI_LIMITE_TPM: int | None = None   # tokens por minuto (None = não controlar)
GEMINI_LIMITE_RPD: int | None = None   # requisições por dia (None = não controlar)

# Pausa mínima entre chamadas ao Gemini (segundos). 0 = sem pausa forçada.
# Útil para evitar rajadas que acionem rate limiting mesmo abaixo do RPM.
GEMINI_PAUSA_ENTRE_CHAMADAS_S: float = 0.0


def estimar_custo_lote(
    n_execucoes: int,
    tokens_entrada_por_chamada: int,
    tokens_saida_por_chamada: int,
    model: str,
    n_iteracoes: float = 1.0,
) -> Decimal:
    """Estima o custo total de um lote de execuções antes de iniciá-lo.

    n_iteracoes é a média esperada de iterações (use 1 para single-shot,
    1.5–3 para agentic com base em experimentos anteriores).
    """
    if model not in PRECOS:
        raise ValueError(f"Modelo {model!r} não tem preço configurado.")
    p = PRECOS[model]
    custo_por_exec = (
        Decimal(tokens_entrada_por_chamada) * p["entrada_por_token"] * Decimal(str(n_iteracoes))
        + Decimal(tokens_saida_por_chamada) * p["saida_por_token"] * Decimal(str(n_iteracoes))
    )
    return custo_por_exec * n_execucoes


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
