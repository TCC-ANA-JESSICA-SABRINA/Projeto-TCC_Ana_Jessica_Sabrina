
from time import perf_counter
from typing import Any

from app.strategies.base import BaseStrategy


class SingleShotStrategy(BaseStrategy):
    """Gera testes com uma única chamada ao modelo."""

    def generate(
        self,
        task: dict[str, Any],
        client: Any,
        execute_tests=None,
    ) -> dict[str, Any]:
        inicio = perf_counter()

        resposta = client.generate(task)

        duracao = perf_counter() - inicio

        return {
            "generated_tests": resposta["generated_tests"],
            "iterations": 1,
            "calls": [
                {
                    "duration_seconds": duracao,
                    "input_tokens": resposta.get("input_tokens", 0),
                    "output_tokens": resposta.get("output_tokens", 0),
                }
            ],
        }
