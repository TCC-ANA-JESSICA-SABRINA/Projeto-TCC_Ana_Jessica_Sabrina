"""Orquestra a execuÃ§Ã£o de um experimento e persiste os resultados.

Fluxo:
  1. Escolha de estratÃ©gia (single-shot ou agentic).
  2. ExecuÃ§Ã£o via strategy.generate().
  3. ConversÃ£o de tokens para o formato de mÃ©tricas.
  4. CÃ¡lculo de totais e custo com Decimal.
  5. PersistÃªncia via salvar_execucao_organizada().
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
from app.evaluation.results import salvar_execucao_organizada
from app.executor.executor import Executor as TestExecutor
from app.strategies.agentic import AgenticStrategy
from app.strategies.single_shot import SingleShotStrategy


def _chamadas_para_metricas(calls: list[dict]) -> list[dict]:
    """Converte campos input_tokens/output_tokens â†’ tokens_entrada/tokens_saida."""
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
            f"PreÃ§os nÃ£o configurados para o modelo {model!r}. "
            f"Modelos com preÃ§o definido: {list(PRECOS.keys())}"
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
    repetition: int = 1,
) -> dict[str, Any]:
    """
    Executa single-shot ou agentic para uma tarefa, calcula mÃ©tricas e persiste.

    ParÃ¢metros
    ----------
    task               : tarefa no formato de experiments/tasks.json
    client             : adaptador LLM (AnthropicClient, GeminiClient ou fake)
    model              : ID do modelo conforme PRECOS em config.py
    strategy_name      : "single-shot" ou "agentic"
    diretorio_resultados: pasta de saÃ­da para o JSON
    execute_tests      : executor opcional; padrÃ£o usa TestExecutor()

    Retorna o dict persistido (campos de CAMPOS).
    """
    if isinstance(repetition, bool) or not isinstance(repetition, int) or repetition < 1:
        raise ValueError("repetition deve ser um inteiro positivo.")
    if strategy_name not in ("single-shot", "agentic"):
        raise ValueError(
            f"EstratÃ©gia desconhecida: {strategy_name!r}. Use 'single-shot' ou 'agentic'."
        )
    preco_entrada, preco_saida = _obter_precos(model)
    if execute_tests is None:
        execute_tests = TestExecutor().execute

    class FalhaLLM(Exception):
        pass

    class FalhaExecucao(Exception):
        pass

    class ClienteRastreado:
        def generate(self, *args, **kwargs):
            try:
                return client.generate(*args, **kwargs)
            except Exception as exc:
                raise FalhaLLM(str(exc)) from exc

    def executar_rastreado(*args, **kwargs):
        try:
            return execute_tests(*args, **kwargs)
        except Exception as exc:
            raise FalhaExecucao(str(exc)) from exc

    inicio = perf_counter()
    resultado = {
        "experiment_id": uuid.uuid4().hex, "task_id": task.get("id"),
        "model": model, "strategy": strategy_name, "repetition": repetition,
        "duration_seconds": None, "input_tokens": 0, "output_tokens": 0,
        "total_tokens": 0, "estimated_cost": "0", "generated_tests": None,
        "status": "SUCCESS", "error_message": None,
    }
    try:
        if strategy_name == "single-shot":
            saida = SingleShotStrategy().generate(task=task, client=ClienteRastreado())
        elif strategy_name == "agentic":
            saida = AgenticStrategy(max_iterations=AGENTIC_MAX_ITERATIONS).generate(
                task=task, client=ClienteRastreado(), execute_tests=executar_rastreado,
            )
        else:
            raise ValueError(
                f"EstratÃ©gia desconhecida: {strategy_name!r}. Use 'single-shot' ou 'agentic'."
            )
        chamadas_metricas = _chamadas_para_metricas(saida["calls"])
        tokens_entrada = somar_tokens_entrada(chamadas_metricas)
        tokens_saida = somar_tokens_saida(chamadas_metricas)
        custo = calcular_custo(tokens_entrada, tokens_saida, preco_entrada, preco_saida)
        resultado.update({
            "duration_seconds": perf_counter() - inicio,
            "input_tokens": tokens_entrada, "output_tokens": tokens_saida,
            "total_tokens": calcular_total_tokens(tokens_entrada, tokens_saida),
            "estimated_cost": str(custo), "generated_tests": saida.get("generated_tests"),
        })
        if saida.get("execution_success") is False:
            erro_execucao = saida.get("execution_error") or "Os testes gerados não passaram na execução."
            resultado.update({
                "status": "TIMEOUT" if "timeout" in erro_execucao.lower() else "EXECUTION_ERROR",
                "error_message": erro_execucao,
            })
    except Exception as exc:
        causa = exc
        while causa.__cause__ is not None:
            causa = causa.__cause__
        if isinstance(exc, FalhaExecucao):
            status = "TIMEOUT" if "timeout" in str(exc).lower() else "EXECUTION_ERROR"
        elif isinstance(exc, FalhaLLM):
            status = "TIMEOUT" if "timeout" in str(exc).lower() else "LLM_ERROR"
        elif isinstance(exc, TimeoutError):
            status = "TIMEOUT"
        else:
            status = "LLM_ERROR"
        resultado.update({"status": status, "error_message": str(causa),
                          "duration_seconds": perf_counter() - inicio})

    salvar_execucao_organizada(resultado, task, diretorio_resultados)
    return resultado
