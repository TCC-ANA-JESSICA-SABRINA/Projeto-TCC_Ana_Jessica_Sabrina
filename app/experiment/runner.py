"""Orquestra a execução de um experimento e persiste os resultados.

Fluxo:
  1. Escolha de estratégia (single-shot ou agentic).
  2. Execução via strategy.generate() com cliente encapsulado pelo controle de orçamento.
  3. Conversão de tokens para o formato de métricas.
  4. Cálculo de totais e custo com Decimal.
  5. Persistência via salvar_resultado_json() (campos padrão) e JSON estendido
     (metadados adicionais do TCC: complexidade, esforço, repetição, iterações,
     stop_reason, resultado da execução dos testes, chamadas individuais).

Os dois arquivos são vinculados pelo mesmo experiment_id.

Controle de orçamento (BudgetExceedido):
  O bloqueio é PREVENTIVO: o custo é estimado com base nos tokens da chamada
  ANTERIOR. Como o custo real só é conhecido após a resposta, o teto financeiro
  não é exato — a última chamada que ultrapassar o orçamento será concluída
  antes de o bloqueio entrar em vigor. Isso é documentado no stop_reason e nos
  metadados do experimento.
"""

from __future__ import annotations

import json
import uuid
from decimal import Decimal
from pathlib import Path
from time import perf_counter
from typing import Any, Callable

from app.config import AGENTIC_MAX_ITERATIONS, CUSTO_LIMITE_LOTE_USD, PRECOS
from app.evaluation.metrics import (
    calcular_custo,
    calcular_total_tokens,
    somar_tokens_entrada,
    somar_tokens_saida,
)
from app.evaluation.results import salvar_resultado_json, salvar_execucao_organizada
from app.executor.executor import Executor as TestExecutor
from app.strategies.agentic import AgenticStrategy
from app.strategies.single_shot import SingleShotStrategy


class BudgetExceedido(RuntimeError):
    """Levantada quando o orçamento acumulado ultrapassa o limite configurado.

    O controle é preventivo: o bloqueio ocorre ANTES da próxima chamada,
    com base no custo acumulado até o momento. A última chamada que causou
    o estouro já foi concluída — não há garantia de teto financeiro exato.
    """

    def __init__(self, gasto: Decimal, limite: Decimal) -> None:
        self.gasto = gasto
        self.limite = limite
        super().__init__(
            f"Orçamento excedido: gasto acumulado ${gasto:.6f} >= limite ${limite:.2f}. "
            "Nenhuma nova chamada será feita. "
            "Nota: o controle é preventivo; a última chamada já foi concluída antes do bloqueio."
        )


class _ClienteComOrcamento:
    """Proxy de cliente LLM que interrompe novas chamadas ao exceder o orçamento.

    Envolve qualquer cliente compatível (AnthropicClient, GeminiClient ou fake)
    sem alterar a interface pública. O custo é acumulado chamada a chamada usando
    os tokens retornados por cada resposta. A primeira chamada sempre é permitida
    (gasto inicial = 0); o bloqueio ocorre antes das chamadas seguintes.

    Como o custo real só é conhecido após a resposta, o controle é preventivo:
    não garante um teto financeiro exato, mas evita que o gasto cresça sem limite.
    """

    def __init__(self, client: Any, model: str, limite: Decimal) -> None:
        self._client = client
        self._model = model
        self._limite = limite
        self._gasto_acumulado: Decimal = Decimal("0")
        self._preco_entrada, self._preco_saida = _obter_precos(model)

    @property
    def gasto_acumulado(self) -> Decimal:
        return self._gasto_acumulado

    def ping(self) -> dict[str, Any]:
        return self._client.ping()

    def generate(
        self,
        task: dict[str, Any],
        previous_tests: str | None = None,
        execution_feedback: dict | None = None,
    ) -> dict[str, Any]:
        # Verifica antes de cada chamada (exceto a primeira, quando gasto=0).
        if self._gasto_acumulado >= self._limite:
            raise BudgetExceedido(self._gasto_acumulado, self._limite)

        resposta = self._client.generate(
            task=task,
            previous_tests=previous_tests,
            execution_feedback=execution_feedback,
        )

        # Acumula custo com base nos tokens desta resposta.
        custo_chamada = calcular_custo(
            int(resposta.get("input_tokens", 0)),
            int(resposta.get("output_tokens", 0)),
            self._preco_entrada,
            self._preco_saida,
        )
        self._gasto_acumulado += custo_chamada
        return resposta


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
    limite_orcamento: Decimal | None = None,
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
    limite_orcamento   : teto de custo (USD) para este experimento; se None, usa
                         CUSTO_LIMITE_LOTE_USD de config.py. Passe Decimal("Infinity")
                         para desativar. O controle é PREVENTIVO (veja BudgetExceedido).

    Retorna o dict com campos padrão + metadados estendidos.
    Levanta BudgetExceedido se o limite for atingido antes de concluir.
    """
    if execute_tests is None:
        execute_tests = TestExecutor().execute

    limite = limite_orcamento if limite_orcamento is not None else CUSTO_LIMITE_LOTE_USD
    cliente_controlado = _ClienteComOrcamento(client, model, limite)

    inicio = perf_counter()
    execution_result: dict | None = None
    budget_excedido = False
    gasto_no_bloqueio: Decimal | None = None

    try:
        if strategy_name == "single-shot":
            saida = SingleShotStrategy().generate(task=task, client=cliente_controlado)
            execution_result = execute_tests(saida.get("generated_tests", ""))
        elif strategy_name == "agentic":
            saida = AgenticStrategy(max_iterations=AGENTIC_MAX_ITERATIONS).generate(
                task=task,
                client=cliente_controlado,
                execute_tests=execute_tests,
            )
        else:
            raise ValueError(
                f"Estratégia desconhecida: {strategy_name!r}. Use 'single-shot' ou 'agentic'."
            )
    except BudgetExceedido as exc:
        budget_excedido = True
        gasto_no_bloqueio = exc.gasto
        # Re-levanta para o chamador decidir se quer parar o lote inteiro.
        raise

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
        "status": "SUCCESS",
        "error_message": None,
        "repetition": repetition,
    }

    salvar_resultado_json(resultado, diretorio_resultados)
    salvar_execucao_organizada(resultado, task, diretorio_resultados)

    stop_reason = saida.get("stop_reason", "single_call")
    if budget_excedido:
        stop_reason = "budget_exceeded"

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
        "stop_reason": stop_reason,
        "execution_result": execution_result,
        "first_generated_tests": saida.get("first_generated_tests"),
        "generated_tests": saida.get("generated_tests"),
        "calls_detail": saida["calls"],
        "budget_limit_usd": str(limite) if limite != Decimal("Infinity") else None,
        "budget_exceeded": budget_excedido,
        "budget_at_block_usd": str(gasto_no_bloqueio) if gasto_no_bloqueio is not None else None,
    }

    _salvar_metadados_estendidos(metadados, diretorio_resultados)

    resultado.update({
        "num_calls": metadados["num_calls"],
        "num_iterations": metadados["num_iterations"],
        "stop_reason": stop_reason,
        "execution_result": execution_result,
        "complexity": complexity or task.get("complexity"),
    })
    return resultado
