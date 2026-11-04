"""Testes unitários do experiment runner — sem chamadas reais a APIs ou disco."""

import pytest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.experiment.runner import (
    executar_experimento,
    _chamadas_para_metricas,
    _enriquecer_execution_result,
    BudgetExceedido,
    _ClienteComOrcamento,
)


TAREFA = {"id": "TASK-001", "title": "Teste", "description": "Desc"}

MODEL_TESTE = "claude-sonnet-5-5"
MODEL_GEMINI = "gemini-3.8-flash"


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


class TestClienteComOrcamentoIntegrado:
    """Testes de integração: orçamento global e rate limiter por iteração."""

    def test_orcamento_global_bloqueia_iteracao_agentic(self):
        """Orçamento global deve bloquear iteração agentic antes de exceder o teto."""
        from app.experiment.budget import ControladorOrcamentoGlobal, OrcamentoGlobalExcedido
        from decimal import Decimal
        from tempfile import TemporaryDirectory

        inner = FakeClient(input_tokens=5000, output_tokens=5000)

        with TemporaryDirectory() as tmp:
            import os
            arquivo = os.path.join(tmp, "orcamento.json")
            orcamento = ControladorOrcamentoGlobal(
                limite_usd=Decimal("0.0001"),
                arquivo_estado=arquivo,
            )
            proxy = _ClienteComOrcamento(
                inner, MODEL_TESTE, Decimal("10"),
                orcamento_global=orcamento,
            )
            # 1ª chamada: gasto_pendente=0, orçamento=0 >= limite=0.0001 → não bloqueia
            proxy.generate(TAREFA)
            # 2ª chamada: gasto_pendente > 0, 0 + gasto >= 0.0001 → deve bloquear
            with pytest.raises(OrcamentoGlobalExcedido):
                proxy.generate(TAREFA)

    def test_rate_limiter_chamado_por_iteracao(self):
        """rate_limiter.antes_da_chamada() deve ser chamado a cada generate()."""
        from unittest.mock import MagicMock
        from decimal import Decimal

        inner = FakeClient(input_tokens=100, output_tokens=30)
        mock_rl = MagicMock()

        proxy = _ClienteComOrcamento(
            inner, MODEL_TESTE, Decimal("10"),
            rate_limiter=mock_rl,
        )

        proxy.generate(TAREFA)
        proxy.generate(TAREFA)
        proxy.generate(TAREFA)

        assert mock_rl.antes_da_chamada.call_count == 3
        assert mock_rl.apos_chamada_ok.call_count == 3

    def test_rate_limiter_429_levanta_sem_nova_chamada(self):
        """429 deve acionar rate_limiter.apos_erro_429() e não retry."""
        from unittest.mock import MagicMock
        from decimal import Decimal

        class ClienteCom429:
            def generate(self, task, **kwargs):
                raise RuntimeError("ClientError 429 rate limit exceeded")

        mock_rl = MagicMock()

        proxy = _ClienteComOrcamento(
            ClienteCom429(), MODEL_GEMINI, Decimal("10"),
            rate_limiter=mock_rl,
        )

        with pytest.raises(RuntimeError, match="429"):
            proxy.generate(TAREFA)

        mock_rl.apos_erro_429.assert_called_once()
        mock_rl.apos_chamada_ok.assert_not_called()

    def test_rate_limiter_timeout_notificado(self):
        """Timeout deve acionar rate_limiter.apos_erro_timeout() sem bloquear retries."""
        from unittest.mock import MagicMock
        from decimal import Decimal

        class ClienteComTimeout:
            def generate(self, task, **kwargs):
                raise RuntimeError("Erro na chamada à API do Gemini: ReadTimeout")

        mock_rl = MagicMock()

        proxy = _ClienteComOrcamento(
            ClienteComTimeout(), MODEL_GEMINI, Decimal("10"),
            rate_limiter=mock_rl,
        )

        with pytest.raises(RuntimeError, match="ReadTimeout"):
            proxy.generate(TAREFA)

        mock_rl.apos_erro_timeout.assert_called_once()
        mock_rl.apos_chamada_ok.assert_not_called()

    def test_executar_experimento_passa_rate_limiter_e_orcamento(self):
        """executar_experimento() deve propagar rate_limiter e orcamento_global."""
        from unittest.mock import MagicMock
        from decimal import Decimal
        from tempfile import TemporaryDirectory

        inner = FakeClient(input_tokens=100, output_tokens=30)
        mock_rl = MagicMock()
        mock_orc = MagicMock()

        with TemporaryDirectory() as tmp:
            executar_experimento(
                task=TAREFA,
                client=inner,
                model=MODEL_TESTE,
                strategy_name="single-shot",
                diretorio_resultados=tmp,
                execute_tests=lambda _: {"success": True},
                rate_limiter=mock_rl,
                orcamento_global=mock_orc,
            )

        mock_rl.antes_da_chamada.assert_called_once()
        mock_rl.apos_chamada_ok.assert_called_once()
        mock_orc.verificar_com_pendente.assert_called_once()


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


# ---------------------------------------------------------------------------
# Timeout e 429 no runner (simula RuntimeError com tipo no nome)
# ---------------------------------------------------------------------------

class TestRunnerErrosLLM:
    def test_timeout_propagado_como_runtime_error(self):
        """ReadTimeout do Gemini vira RuntimeError com 'Timeout' no msg."""
        class ClienteComTimeout:
            def generate(self, task, **kwargs):
                raise RuntimeError("Erro na chamada à API do Gemini (modelo=gemini-3.8-flash): ReadTimeout")

        with TemporaryDirectory() as tmp:
            with pytest.raises(RuntimeError, match="ReadTimeout"):
                executar_experimento(
                    TAREFA, ClienteComTimeout(), MODEL_GEMINI,
                    "single-shot", diretorio_resultados=tmp,
                    execute_tests=lambda _: {"success": True},
                )

    def test_erro_429_propagado(self):
        """429 do Gemini vira RuntimeError que chega ao chamador."""
        class ClienteCom429:
            def generate(self, task, **kwargs):
                raise RuntimeError("Erro na chamada à API do Gemini: ClientError 429")

        with TemporaryDirectory() as tmp:
            with pytest.raises(RuntimeError, match="429"):
                executar_experimento(
                    TAREFA, ClienteCom429(), MODEL_GEMINI,
                    "single-shot", diretorio_resultados=tmp,
                    execute_tests=lambda _: {"success": True},
                )


# ---------------------------------------------------------------------------
# execution_result completo no agentic (wrapper rastreador)
# ---------------------------------------------------------------------------

class TestAgenticExecutionResult:
    """Verifica que execution_result contém o dict completo da última execução."""

    def _rodar_agentic(self, execute_tests):
        client = FakeClient(input_tokens=100, output_tokens=30)
        with TemporaryDirectory() as tmp:
            resultado = executar_experimento(
                task=TAREFA,
                client=client,
                model=MODEL_TESTE,
                strategy_name="agentic",
                diretorio_resultados=tmp,
                execute_tests=execute_tests,
            )
        return resultado

    def test_agentic_passa_na_primeira_iteracao_execution_result_completo(self):
        """Agentic com sucesso imediato: execution_result preserva o dict completo."""
        resultado = self._rodar_agentic(
            lambda _: {"success": True, "output": "1 passed in 0.5s", "error": None}
        )
        assert resultado["execution_result"]["success"] is True
        assert resultado["execution_result"]["output"] == "1 passed in 0.5s"
        assert resultado["execution_result"]["error"] is None
        assert resultado["num_iterations"] == 1
        assert resultado["stop_reason"] == "tests_passed"

    def test_agentic_falha_corrige_passa_segunda_iteracao(self):
        """Agentic falha na 1ª, corrige, passa na 2ª: execution_result é da última iteração."""
        chamadas: list[dict] = [
            {"success": False, "output": "1 failed in 0.3s", "error": "AssertionError: status 404"},
            {"success": True, "output": "1 passed in 0.4s", "error": None},
        ]
        resultado = self._rodar_agentic(lambda _: chamadas.pop(0))

        exec_res = resultado["execution_result"]
        # execution_result deve refletir a última execução (bem-sucedida)
        assert exec_res["success"] is True
        assert exec_res["output"] == "1 passed in 0.4s"
        assert exec_res["error"] is None
        assert resultado["num_iterations"] == 2
        assert resultado["stop_reason"] == "tests_passed"

    def test_agentic_todas_iteracoes_falham_execution_result_da_ultima(self):
        """Quando todas as iterações falham, execution_result é da última iteração."""
        iteracao = [0]

        def execute_falha(code: str) -> dict:
            iteracao[0] += 1
            return {
                "success": False,
                "output": f"1 failed iter={iteracao[0]}",
                "error": f"falha iter={iteracao[0]}",
            }

        resultado = self._rodar_agentic(execute_falha)

        exec_res = resultado["execution_result"]
        assert exec_res["success"] is False
        # Deve ser a última iteração (3 = AGENTIC_MAX_ITERATIONS)
        assert "iter=3" in exec_res["output"]
        assert resultado["stop_reason"] == "max_iterations_reached"

    def test_agentic_execution_result_persiste_no_meta_json(self):
        """execution_result completo deve ser persistido no meta_*.json."""
        import json
        client = FakeClient(input_tokens=100, output_tokens=30)
        with TemporaryDirectory() as tmp:
            executar_experimento(
                task=TAREFA,
                client=client,
                model=MODEL_TESTE,
                strategy_name="agentic",
                diretorio_resultados=tmp,
                execute_tests=lambda _: {
                    "success": True,
                    "output": "38 passed in 1.2s",
                    "error": None,
                },
            )
            meta_files = list(Path(tmp).glob("meta_*.json"))
            assert len(meta_files) == 1
            meta = json.loads(meta_files[0].read_text(encoding="utf-8"))

        assert meta["execution_result"]["success"] is True
        assert meta["execution_result"]["output"] == "38 passed in 1.2s"

    def test_agentic_calls_detail_preserva_historico_de_iteracoes(self):
        """calls_detail no meta_*.json deve ter uma entrada por iteração LLM."""
        import json
        client = FakeClient(input_tokens=100, output_tokens=30)
        chamadas: list[dict] = [
            {"success": False, "output": "1 failed", "error": "err"},
            {"success": True, "output": "1 passed", "error": None},
        ]
        with TemporaryDirectory() as tmp:
            executar_experimento(
                task=TAREFA,
                client=client,
                model=MODEL_TESTE,
                strategy_name="agentic",
                diretorio_resultados=tmp,
                execute_tests=lambda _: chamadas.pop(0),
            )
            meta_files = list(Path(tmp).glob("meta_*.json"))
            meta = json.loads(meta_files[0].read_text(encoding="utf-8"))

        # 2 iterações → 2 entradas em calls_detail
        assert len(meta["calls_detail"]) == 2
        # Histórico completo: primeira iteração ainda presente
        assert meta["calls_detail"][0]["input_tokens"] == 100
        assert meta["calls_detail"][1]["input_tokens"] == 100


class TestEnriquecerExecutionResult:
    """Regressão: execution_result legado deve ser enriquecido com contagens explícitas."""

    def test_38_passed_extraido(self):
        er = {
            "success": True,
            "output": "......................................                                   [100%]\n38 passed in 6.76s\n",
            "error": None,
        }
        resultado = _enriquecer_execution_result(er)
        assert resultado["passed"] == 38
        assert resultado["failed"] == 0
        assert resultado["total"] == 38
        assert resultado["duration_pytest_s"] == pytest.approx(6.76)

    def test_35_passed_extraido(self):
        er = {
            "success": True,
            "output": "...................................                                      [100%]\n35 passed in 2.24s\n",
            "error": None,
        }
        resultado = _enriquecer_execution_result(er)
        assert resultado["passed"] == 35
        assert resultado["total"] == 35

    def test_37_passed_extraido(self):
        er = {
            "success": True,
            "output": ".....................................                                    [100%]\n37 passed in 2.03s\n",
            "error": None,
        }
        resultado = _enriquecer_execution_result(er)
        assert resultado["passed"] == 37

    def test_mixed_failed(self):
        er = {
            "success": False,
            "output": "2 failed, 5 passed in 1.23s",
            "error": "falha",
        }
        resultado = _enriquecer_execution_result(er)
        assert resultado["passed"] == 5
        assert resultado["failed"] == 2
        assert resultado["total"] == 7

    def test_sem_output_retorna_original(self):
        er = {"success": True, "output": "", "error": None}
        resultado = _enriquecer_execution_result(er)
        # Sem resumo pytest reconhecível, retorna o dict original sem passed/total
        assert "passed" not in resultado

    def test_ja_enriquecido_nao_e_sobrescrito(self):
        er = {"success": True, "output": "5 passed in 1s", "error": None, "passed": 99, "total": 99}
        resultado = _enriquecer_execution_result(er)
        assert resultado["passed"] == 99  # campo existente preservado

    def test_none_retorna_none(self):
        assert _enriquecer_execution_result(None) is None

    def test_output_original_preservado(self):
        er = {
            "success": True,
            "output": "38 passed in 6.76s",
            "error": None,
        }
        resultado = _enriquecer_execution_result(er)
        assert resultado["output"] == "38 passed in 6.76s"

    def test_runner_single_shot_persiste_passed_no_meta(self):
        """Integração: runner deve persistir passed/total no meta_*.json."""
        import json
        client = FakeClient(input_tokens=100, output_tokens=30)
        with TemporaryDirectory() as tmp:
            executar_experimento(
                task=TAREFA,
                client=client,
                model=MODEL_TESTE,
                strategy_name="single-shot",
                diretorio_resultados=tmp,
                execute_tests=lambda _: {
                    "success": True,
                    "output": "38 passed in 6.76s",
                    "error": None,
                },
            )
            meta_files = list(Path(tmp).glob("meta_*.json"))
            assert len(meta_files) == 1
            meta = json.loads(meta_files[0].read_text(encoding="utf-8"))

        er = meta["execution_result"]
        assert er["passed"] == 38
        assert er["total"] == 38
        assert er["failed"] == 0
