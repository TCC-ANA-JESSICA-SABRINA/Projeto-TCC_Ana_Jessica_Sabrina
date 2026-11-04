"""Orquestra a execução de um experimento e persiste os resultados.

Fluxo:
  1. Escolha de estratégia (single-shot ou agentic).
  2. Execução via strategy.generate().
  3. Conversão de tokens para o formato de métricas.
  4. Cálculo de totais e custo com Decimal.
  5. Persistência via salvar_resultado_json() (campos padrão) e JSON estendido
     (metadados adicionais do TCC: complexidade, esforço, repetição, iterações,
     stop_reason, resultado da execução dos testes, chamadas individuais).

Os dois arquivos são vinculados pelo mesmo experiment_id.
"""

from __future__ import annotations

import json
import uuid
from decimal import Decimal
from pathlib import Path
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


def _salvar_metadados_estendidos(
    metadados: dict[str, Any],
    diretorio: str,
) -> Path:
    """Persiste metadados estendidos como JSON em arquivo exclusivo com UUID."""
    destino = Path(diretorio)
    destino.mkdir(parents=True, exist_ok=True)
    while True:
        caminho = destino / f"meta_{uuid.uuid4().hex}.json"
        try:
            arquivo = caminho.open("x", encoding="utf-8")
        except FileExistsError:
            continue
        with arquivo:
            json.dump(metadados, arquivo, ensure_ascii=False, allow_nan=False, indent=2)
        return caminho


def executar_experimento(
    task: dict[str, Any],
    client: Any,
    model: str,
    strategy_name: str,
    diretorio_resultados: str = "results",
    execute_tests: Callable | None = None,
    complexity: str | None = None,
    effort: str | None = None,
    repetition: int | None = None,
    is_pilot: bool = False,
) -> dict[str, Any]:
    """
    Executa single-shot ou agentic para uma tarefa, calcula métricas e persiste.

    Parâmetros
    ----------
    task               : tarefa no formato de experiments/tasks.json
    client             : adaptador LLM (AnthropicClient, GeminiClient ou fake)
    model              : ID do modelo conforme PRECOS em config.py
    strategy_name      : "single-shot" ou "agentic"
    diretorio_resultados: pasta de saída para os JSONs
    execute_tests      : executor opcional; padrão usa TestExecutor()
    complexity         : nível de complexidade da tarefa ("low", "medium", "high")
    effort             : nível de esforço configurado no modelo ("medium")
    repetition         : número da repetição (1, 2 ou 3)
    is_pilot           : True para execuções piloto (separadas dos resultados oficiais)

    Retorna o dict com campos padrão + metadados estendidos.
    """
    if execute_tests is None:
        execute_tests = TestExecutor().execute

    inicio = perf_counter()
    execution_result: dict | None = None

    if strategy_name == "single-shot":
        saida = SingleShotStrategy().generate(task=task, client=client)
        # Executa os testes gerados para registro (sem retornar feedback à LLM).
        execution_result = execute_tests(saida.get("generated_tests", ""))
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

    experiment_id = uuid.uuid4().hex

    resultado = {
        "experiment_id": experiment_id,
        "task_id": task.get("id"),
        "model": model,
        "strategy": strategy_name,
        "duration_seconds": duracao,
        "input_tokens": tokens_entrada,
        "output_tokens": tokens_saida,
        "total_tokens": total,
        "estimated_cost": str(custo),
        "generated_tests": saida.get("generated_tests"),
    }

    salvar_resultado_json(resultado, diretorio_resultados)

    # Metadados estendidos — vinculados pelo experiment_id.
    metadados = {
        "experiment_id": experiment_id,
        "task_id": task.get("id"),
        "complexity": complexity or task.get("complexity"),
        "model": model,
        "strategy": strategy_name,
        "effort": effort,
        "repetition": repetition,
        "is_pilot": is_pilot,
        "duration_seconds": duracao,
        "input_tokens": tokens_entrada,
        "output_tokens": tokens_saida,
        "total_tokens": total,
        "estimated_cost": str(custo),
        "num_calls": len(saida["calls"]),
        "num_iterations": saida.get("iterations", 1),
        "stop_reason": saida.get("stop_reason", "single_call"),
        "execution_result": execution_result,
        "first_generated_tests": saida.get("first_generated_tests"),
        "generated_tests": saida.get("generated_tests"),
        "calls_detail": saida["calls"],
    }

    _salvar_metadados_estendidos(metadados, diretorio_resultados)

    resultado.update({
        "num_calls": metadados["num_calls"],
        "num_iterations": metadados["num_iterations"],
        "stop_reason": metadados["stop_reason"],
        "execution_result": execution_result,
    })
    return resultado
