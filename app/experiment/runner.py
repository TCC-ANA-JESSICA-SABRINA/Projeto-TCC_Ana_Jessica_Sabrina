"""Orquestra a execução de um experimento e persiste os resultados.

Fluxo:
  1. Escolha de estratégia (single-shot ou agentic).
  2. Execução via strategy.generate().
  3. Conversão de tokens para o formato de métricas.
  4. Cálculo de totais e custo com Decimal.
  5. Persistência via salvar_resultado_json().
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from time import perf_counter
from typing import Any, Callable

from app.config import AGENTIC_MAX_ITERATIONS, PRECOS
from app.evaluation.metrics import (
    calcular_custo,
    calcular_total_tokens,
    somar_tokens_entrada,
    somar_tokens_saida,
)
from app.evaluation.results import salvar_resultado_json
from app.executor.test_executor import Executor as TestExecutor
from app.strategies.agentic import AgenticStrategy
from app.strategies.single_shot import SingleShotStrategy


def _chamadas_para_metricas(calls: list[dict]) -> list[dict]:
    """Converte campos input_tokens/output_tokens → tokens_entrada/tokens_saida."""
    return [
        {
            "tokens_entrada": int(c.get("input_tokens", 0)),
            "tokens_saida": int(c.get("output_tokens", 0)),
        }
        for c in calls
    ]


def _obter_precos(model: str) -> tuple[Decimal, Decimal]:
    """Retorna (preco_entrada_por_token, preco_saida_por_token) para o modelo."""
    if model not in PRECOS:
        raise ValueError(
            f"Preços não configurados para o modelo {model!r}. "
            f"Modelos com preço definido: {list(PRECOS.keys())}"
        )
    p = PRECOS[model]
    return p["entrada_por_token"], p["saida_por_token"]


def executar_experimento(
    task: dict[str, Any],
    client: Any,
    model: str,
    strategy_name: str,
    diretorio_resultados: str = "results",
    execute_tests: Callable | None = None,
) -> dict[str, Any]:
    """
    Executa single-shot ou agentic para uma tarefa, calcula métricas e persiste.

    Parâmetros
    ----------
    task                : tarefa no formato de experiments/tasks.json
    client              : adaptador LLM (AnthropicClient, GeminiClient ou fake)
    model               : ID do modelo conforme PRECOS em config.py
    strategy_name       : "single-shot" ou "agentic"
    diretorio_resultados: pasta de saída para o JSON
    execute_tests       : executor opcional; padrão usa TestExecutor()

    Retorna o dict persistido (campos de CAMPOS).
    """
    if execute_tests is None:
        execute_tests = TestExecutor().execute

    inicio = perf_counter()

    if strategy_name == "single-shot":
        saida = SingleShotStrategy().generate(task=task, client=client)
    elif strategy_name == "agentic":
        saida = AgenticStrategy(max_iterations=AGENTIC_MAX_ITERATIONS).generate(
            task=task,
            client=client,
            execute_tests=execute_tests,
        )
    else:
        raise ValueError(
            f"Estratégia desconhecida: {strategy_name!r}. Use 'single-shot' ou 'agentic'."
        )

    duracao = perf_counter() - inicio

    chamadas_metricas = _chamadas_para_metricas(saida["calls"])
    tokens_entrada = somar_tokens_entrada(chamadas_metricas)
    tokens_saida = somar_tokens_saida(chamadas_metricas)
    total = calcular_total_tokens(tokens_entrada, tokens_saida)

    preco_entrada, preco_saida = _obter_precos(model)
    custo = calcular_custo(tokens_entrada, tokens_saida, preco_entrada, preco_saida)

    resultado = {
        "experiment_id": uuid.uuid4().hex,
        "task_id": task.get("id"),
        "model": model,
        "strategy": strategy_name,
        "duration_seconds": duracao,
        "input_tokens": tokens_entrada,
        "output_tokens": tokens_saida,
        "total_tokens": total,
        "estimated_cost": str(custo),
        "generated_tests": saida.get("generated_tests"),
        "status": "SUCCESS",
        "error_message": None,
    }

    salvar_resultado_json(resultado, diretorio_resultados)
    return resultado