"""Testes unitários do executor de testes — sem chamadas reais à API."""

import pytest
from unittest.mock import patch, MagicMock

from app.executor.test_executor import Executor as TestExecutor


class TestTestExecutor:
    def test_codigo_que_passa(self):
        executor = TestExecutor(timeout=30)
        code = "def test_ok():\n    assert 1 + 1 == 2\n"
        resultado = executor.execute(code)
        assert resultado["success"] is True
        assert resultado["error"] is None

    def test_codigo_que_falha(self):
        executor = TestExecutor(timeout=30)
        code = "def test_falha():\n    assert 1 == 2\n"
        resultado = executor.execute(code)
        assert resultado["success"] is False
        assert resultado["error"] is not None

    def test_codigo_vazio(self):
        executor = TestExecutor(timeout=30)
        resultado = executor.execute("   ")
        assert resultado["success"] is False
        assert "vazio" in resultado["error"].lower()

    def test_timeout_simulado(self):
        import subprocess
        executor = TestExecutor(timeout=5)
        with patch("app.executor.test_executor.subprocess.run",
                   side_effect=subprocess.TimeoutExpired(cmd="pytest", timeout=5)):
            resultado = executor.execute("def test_x(): pass")
        assert resultado["success"] is False
        assert "Timeout" in resultado["error"]

    def test_falha_ao_iniciar_subprocesso(self):
        executor = TestExecutor(timeout=5)
        with patch("app.executor.test_executor.subprocess.run",
                   side_effect=OSError("não encontrado")):
            resultado = executor.execute("def test_x(): pass")
        assert resultado["success"] is False
        assert resultado["error"] is not None

    def test_timeout_invalido(self):
        with pytest.raises(ValueError):
            TestExecutor(timeout=0)
        with pytest.raises(ValueError):
            TestExecutor(timeout=-1)
        with pytest.raises(ValueError):
            TestExecutor(timeout=True)

    def test_codigo_nao_string(self):
        executor = TestExecutor()
        with pytest.raises(TypeError):
            executor.execute(123)  # type: ignore
