from time import perf_counter
from typing import Any, Callable

from app.strategies.base import BaseStrategy


class AgenticStrategy(BaseStrategy):
    """Gera testes e os aprimora usando feedback da execução."""

    def __init__(self, max_iterations: int = 3):
        if isinstance(max_iterations, bool) or not isinstance(max_iterations, int):
            raise TypeError("max_iterations deve ser um inteiro.")

        if max_iterations < 1:
            raise ValueError("max_iterations deve ser pelo menos 1.")

        self.max_iterations = max_iterations

    def generate(
        self,
        task: dict[str, Any],
        client: Any,
        execute_tests: Callable | None = None,
    ) -> dict[str, Any]:
        if execute_tests is None:
            raise ValueError(
                "A estratégia agentic precisa de uma função execute_tests."
            )

        inicio = perf_counter()

        chamadas = []
        feedback = None
        testes = None
        testes_iniciais = None
        resultado_execucao = None
        stop_reason = "max_iterations_reached"

        for _ in range(self.max_iterations):
            inicio_chamada = perf_counter()

            # Na 1ª chamada testes e feedback são None: o prompt é o mesmo do
            # single-shot (documentação do JAVAL + tarefa).
            resposta = client.generate(
                task=task,
                previous_tests=testes,
                execution_feedback=feedback,
            )

            duracao = perf_counter() - inicio_chamada

            chamadas.append(
                {
                    "duration_seconds": duracao,
                    "input_tokens": resposta.get("input_tokens", 0),
                    "output_tokens": resposta.get("output_tokens", 0),
                }
            )

            testes = resposta["generated_tests"]
            if len(chamadas) == 1:
                testes_iniciais = testes

            resultado_execucao = execute_tests(testes)

            if resultado_execucao.get("success", False):
                stop_reason = "tests_passed"
                break

            feedback = resultado_execucao
        else:
            stop_reason = "max_iterations_reached"

        return {
            "generated_tests": testes,
            "first_generated_tests": testes_iniciais,
            "iterations": len(chamadas),
            "stop_reason": stop_reason,
            "calls": chamadas,
            "duration_seconds": perf_counter() - inicio,
            "execution_success": resultado_execucao.get("success", False) if resultado_execucao else False,
            "execution_error": resultado_execucao.get("error") if resultado_execucao else None,
        }