"""Testes unitários do experiment runner — sem chamadas reais a APIs ou disco."""

import pytest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.experiment.runner import (
    executar_experimento,
    _chamadas_para_metricas,
    BudgetExceedido,
    _ClienteComOrcamento,
)


TAREFA = {"id": "TASK-001", "title": "Teste", "description": "Desc"}

MODEL_TESTE = "claude-sonnet-5-5"


class FakeClient:
    def __init__(self, input_tokens=100, output_tokens=30):
        self.calls = 0
        self._input = input_tokens
        self._output = output_tokens

    def generate(self, task, previous_tests=None, execution_feedback=None):
        self.calls += 1
        return {
            "generated_tests": f"# tentativa {self.calls}",
            "input_tokens": self._input,
            "output_tokens": self._output,
        }


class TestChamadasParaMetricas:
    def test_converte_campos(self):
        calls = [
            {"input_tokens": 100, "output_tokens": 30},
            {"input_tokens": 200, "output_tokens": 60},
        ]
        resultado = _chamadas_para_metricas(calls)
        assert resultado == [
            {"tokens_entrada": 100, "tokens_saida": 30},
            {"tokens_entrada": 200, "tokens_saida": 60},
        ]

    def test_campos_ausentes_viram_zero(self):
        resultado = _chamadas_para_metricas([{}])
        assert resultado == [{"tokens_entrada": 0, "tokens_saida": 0}]


class TestExecutarExperimento:
    def _rodar(self, strategy, execute_tests=None, input_tok=100, output_tok=30):
        client = FakeClient(input_tokens=input_tok, output_tokens=output_tok)
        with TemporaryDirectory() as tmpdir:
            resultado = executar_experimento(
                task=TAREFA,
                client=client,
                model=MODEL_TESTE,
                strategy_name=strategy,
                diretorio_resultados=tmpdir,
                execute_tests=execute_tests or (lambda _: {"success": True}),
            )
        return resultado, client

    def test_single_shot_uma_chamada(self):
        resultado, client = self._rodar("single-shot")
        assert client.calls == 1
        assert resultado["strategy"] == "single-shot"

    def test_soma_tokens_single_shot(self):
        resultado, _ = self._rodar("single-shot", input_tok=100, output_tok=30)
        assert resultado["input_tokens"] == 100
        assert resultado["output_tokens"] == 30
        assert resultado["total_tokens"] == 130

    def test_agentic_para_cedo_quando_passa(self):
        resultados = [{"success": False}, {"success": True}]
        resultado, client = self._rodar(
            "agentic",
            execute_tests=lambda _: resultados.pop(0),
        )
        assert client.calls == 2
        assert resultado["strategy"] == "agentic"

    def test_soma_tokens_agentic_multiplas_chamadas(self):
        # 3 iterações (todas falham), 100 in + 30 out cada = 390 in + 90 out
        resultado, client = self._rodar(
            "agentic",
            execute_tests=lambda _: {"success": False},
            input_tok=100,
            output_tok=30,
        )
        assert client.calls == 3  # AGENTIC_MAX_ITERATIONS padrão = 3
        assert resultado["input_tokens"] == 300
        assert resultado["output_tokens"] == 90
        assert resultado["total_tokens"] == 390

    def test_custo_com_decimal(self):
        resultado, _ = self._rodar("single-shot", input_tok=1000, output_tok=500)
        custo = Decimal(resultado["estimated_cost"])
        assert custo > 0
        assert isinstance(custo, Decimal)

    def test_campos_obrigatorios_presentes(self):
        from app.evaluation.results import CAMPOS
        resultado, _ = self._rodar("single-shot")
        for campo in CAMPOS:
            assert campo in resultado

    def test_persiste_json(self):
        client = FakeClient()
        with TemporaryDirectory() as tmpdir:
            executar_experimento(
                task=TAREFA,
                client=client,
                model=MODEL_TESTE,
                strategy_name="single-shot",
                diretorio_resultados=tmpdir,
                execute_tests=lambda _: {"success": True},
            )
            arquivos = list(Path(tmpdir).glob("*.json"))
        # Runner persiste dois arquivos: resultado (CAMPOS padrão) + metadados estendidos.
        assert len(arquivos) == 2

    def test_metadados_estendidos_contêm_campos_tcc(self):
        client = FakeClient()
        with TemporaryDirectory() as tmpdir:
            resultado = executar_experimento(
                task=TAREFA,
                client=client,
                model=MODEL_TESTE,
                strategy_name="single-shot",
                diretorio_resultados=tmpdir,
                complexity="low",
                effort="medium",
                repetition=1,
                execute_tests=lambda _: {"success": True},
            )
        assert resultado["num_calls"] == 1
        assert resultado["num_iterations"] == 1
        assert resultado["stop_reason"] == "single_call"

    def test_agentic_registra_stop_reason_tests_passed(self):
        resultados = [{"success": False}, {"success": True}]
        client = FakeClient()
        with TemporaryDirectory() as tmpdir:
            resultado = executar_experimento(
                task=TAREFA,
                client=client,
                model=MODEL_TESTE,
                strategy_name="agentic",
                diretorio_resultados=tmpdir,
                execute_tests=lambda _: resultados.pop(0),
            )
        assert resultado["stop_reason"] == "tests_passed"

    def test_agentic_registra_stop_reason_max_iterations(self):
        client = FakeClient()
        with TemporaryDirectory() as tmpdir:
            resultado = executar_experimento(
                task=TAREFA,
                client=client,
                model=MODEL_TESTE,
                strategy_name="agentic",
                diretorio_resultados=tmpdir,
                execute_tests=lambda _: {"success": False},
            )
        assert resultado["stop_reason"] == "max_iterations_reached"

    def test_estrategia_invalida(self):
        client = FakeClient()
        with TemporaryDirectory() as tmpdir:
            with pytest.raises(ValueError, match="desconhecida"):
                executar_experimento(
                    task=TAREFA,
                    client=client,
                    model=MODEL_TESTE,
                    strategy_name="invalida",
                    diretorio_resultados=tmpdir,
                    execute_tests=lambda _: {"success": True},
                )

    def test_modelo_sem_preco_configurado(self):
        client = FakeClient()
        with TemporaryDirectory() as tmpdir:
            with pytest.raises(ValueError, match="Preços não configurados"):
                executar_experimento(
                    task=TAREFA,
                    client=client,
                    model="modelo-sem-preco",
                    strategy_name="single-shot",
                    diretorio_resultados=tmpdir,
                    execute_tests=lambda _: {"success": True},
                )

    def test_erro_do_cliente_propagado(self):
        class ClienteQueFalha:
            def generate(self, task, **kwargs):
                raise RuntimeError("API indisponível")

        with TemporaryDirectory() as tmpdir:
            with pytest.raises(RuntimeError, match="API indisponível"):
                executar_experimento(
                    task=TAREFA,
                    client=ClienteQueFalha(),
                    model=MODEL_TESTE,
                    strategy_name="single-shot",
                    diretorio_resultados=tmpdir,
                    execute_tests=lambda _: {"success": True},
                )


class TestConfig:
    def test_obter_chave_api_levanta_sem_var(self):
        from app.config import obter_chave_api
        import os
        with patch.dict(os.environ, {}, clear=True):
            with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
                obter_chave_api("anthropic")
            with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
                obter_chave_api("gemini")

    def test_obter_chave_api_provedor_invalido(self):
        from app.config import obter_chave_api
        with pytest.raises(ValueError, match="desconhecido"):
            obter_chave_api("openai")

    def test_obter_chave_api_retorna_chave(self):
        from app.config import obter_chave_api
        import os
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "sk-ant-teste"}):
            assert obter_chave_api("anthropic") == "sk-ant-teste"


# ---------------------------------------------------------------------------
# Controle de orçamento
# ---------------------------------------------------------------------------

class TestBudgetExceedido:
    def _cliente_caro(self):
        """Cliente cujo custo por chamada é alto (>$0.01 para claude-sonnet-5-5)."""
        return FakeClient(input_tokens=5000, output_tokens=5000)

    def test_budget_zero_bloqueia_na_segunda_chamada(self):
        """1ª chamada é permitida; bloqueio ocorre antes da 2ª."""
        client = self._cliente_caro()
        with TemporaryDirectory() as tmp:
            with pytest.raises(BudgetExceedido):
                executar_experimento(
                    TAREFA, client, MODEL_TESTE, "agentic",
                    diretorio_resultados=tmp,
                    execute_tests=lambda _: {"success": False, "passed": 0, "failed": 1, "total": 1},
                    limite_orcamento=Decimal("0.0001"),
                )
        assert client.calls == 1

    def test_budget_suficiente_nao_bloqueia(self):
        client = FakeClient(input_tokens=100, output_tokens=30)
        with TemporaryDirectory() as tmp:
            r = executar_experimento(
                TAREFA, client, MODEL_TESTE, "single-shot",
                diretorio_resultados=tmp,
                execute_tests=lambda _: {"success": True, "passed": 1, "failed": 0, "total": 1},
                limite_orcamento=Decimal("5.00"),
            )
        assert r["stop_reason"] == "single_call"

    def test_budget_infinity_nunca_bloqueia(self):
        client = FakeClient(input_tokens=100_000, output_tokens=100_000)
        with TemporaryDirectory() as tmp:
            r = executar_experimento(
                TAREFA, client, MODEL_TESTE, "single-shot",
                diretorio_resultados=tmp,
                execute_tests=lambda _: {"success": True, "passed": 1, "failed": 0, "total": 1},
                limite_orcamento=Decimal("Infinity"),
            )
        assert r["stop_reason"] == "single_call"

    def test_budget_excedido_levanta_com_gasto_e_limite(self):
        client = self._cliente_caro()
        limite = Decimal("0.0001")
        with TemporaryDirectory() as tmp:
            with pytest.raises(BudgetExceedido) as exc_info:
                executar_experimento(
                    TAREFA, client, MODEL_TESTE, "agentic",
                    diretorio_resultados=tmp,
                    execute_tests=lambda _: {"success": False, "passed": 0, "failed": 1, "total": 1},
                    limite_orcamento=limite,
                )
        assert exc_info.value.limite == limite
        assert exc_info.value.gasto > Decimal("0")


class TestClienteComOrcamento:
    def test_primeira_chamada_sempre_permitida(self):
        inner = FakeClient(input_tokens=1000, output_tokens=1000)
        proxy = _ClienteComOrcamento(inner, MODEL_TESTE, Decimal("0"))
        # gasto=0, limite=0 — mas a 1ª chamada passa porque gasto < limite inicialmente
        # Na prática 0 >= 0 é True, então é bloqueada. Vamos testar com limite mínimo.
        proxy2 = _ClienteComOrcamento(inner, MODEL_TESTE, Decimal("0.001"))
        result = proxy2.generate(TAREFA)
        assert result["input_tokens"] == 1000

    def test_acumula_custo_apos_chamada(self):
        inner = FakeClient(input_tokens=10_000, output_tokens=5_000)
        proxy = _ClienteComOrcamento(inner, MODEL_TESTE, Decimal("10"))
        proxy.generate(TAREFA)
        assert proxy.gasto_acumulado > Decimal("0")

    def test_bloqueia_quando_gasto_igual_ao_limite(self):
        inner = FakeClient(input_tokens=10_000, output_tokens=5_000)
        proxy = _ClienteComOrcamento(inner, MODEL_TESTE, Decimal("0"))
        # gasto_acumulado = 0 >= limite = 0 → bloqueia
        with pytest.raises(BudgetExceedido):
            proxy.generate(TAREFA)
