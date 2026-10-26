from abc import ABC, abstractmethod
from typing import Any, Callable


class BaseStrategy(ABC):
    """Interface comum para as estratégias de geração de testes."""

    @abstractmethod
    def generate(
        self,
        task: dict[str, Any],
        client: Any,
        execute_tests: Callable | None = None,
    ) -> dict[str, Any]:
        """Gera testes usando a estratégia selecionada."""
        raise NotImplementedError