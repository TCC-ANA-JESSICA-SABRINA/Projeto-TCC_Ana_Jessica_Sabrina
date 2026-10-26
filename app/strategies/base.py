
from abc import ABC, abstractmethod
from typing import Any


class BaseStrategy(ABC):
    """Interface comum para as estratégias de geração de testes."""

    @abstractmethod
    def generate(
        self,
        task: dict[str, Any],
        client: Any,
    ) -> dict[str, Any]:
        """Gera testes a partir de uma tarefa usando um cliente LLM."""
        raise NotImplementedError
