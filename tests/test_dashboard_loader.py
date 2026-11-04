"""Testes unitários do loader do dashboard — sem chamadas reais à API.

Os campos dos JSONs seguem o schema real do runner (inglês):
  meta_*.json: experiment_id, model, strategy, task_id, complexity, repetition, ...
  resultado_*.json: experiment_id, model, strategy, task_id, generated_tests, ...
O loader mapeia para nomes em português no DataFrame de saída.
"""

import json
import pandas as pd
import pytest

from dashboard.loader import carregar_resultados, _dataframe_vazio


class TestCarregarResultados:
    def test_diretorio_inexistente_retorna_dataframe_vazio(self, tmp_path):
        df = carregar_resultados(tmp_path / "nao_existe")
        assert isinstance(df, pd.DataFrame)
        assert df.empty

    def test_diretorio_vazio_retorna_dataframe_vazio(self, tmp_path):
        df = carregar_resultados(tmp_path)
        assert isinstance(df, pd.DataFrame)
        assert df.empty

    def test_dataframe_vazio_tem_colunas_esperadas(self, tmp_path):
        df = carregar_resultados(tmp_path)
        assert "modelo" in df.columns
        assert "estrategia" in df.columns
        assert "taxa_sucesso" in df.columns

    def test_carrega_meta_e_resultado(self, tmp_path):
        """Verifica mapeamento completo dos campos do runner (inglês) para o DataFrame (português)."""
        meta = {
            "experiment_id": "abc123",
            "model": "claude-sonnet-5-5",
            "strategy": "single-shot",
            "task_id": "T1",
            "repetition": 1,
            "complexity": "baixa",
            "effort": "medium",
            "is_pilot": False,
            "duration_seconds": 12.5,
            "input_tokens": 10000,
            "output_tokens": 5000,
            "total_tokens": 15000,
            "estimated_cost": "0.07",
            "num_iterations": 1,
            "num_calls": 1,
            "stop_reason": "single_call",
            "execution_result": {
                "success": True,
                "passed": 5,
                "failed": 0,
                "total": 5,
            },
        }
        resultado = {
            "experiment_id": "abc123",
            "model": "claude-sonnet-5-5",
            "strategy": "single-shot",
            "task_id": "T1",
            "generated_tests": "def test_x(): pass",
        }
        (tmp_path / "meta_abc123.json").write_text(json.dumps(meta), encoding="utf-8")
        (tmp_path / "resultado_abc123.json").write_text(json.dumps(resultado), encoding="utf-8")

        df = carregar_resultados(tmp_path)
        assert len(df) == 1
        row = df.iloc[0]
        assert row["modelo"] == "claude-sonnet-5-5"
        assert row["estrategia"] == "single-shot"
        assert row["tarefa_id"] == "T1"
        assert row["repeticao"] == 1
        assert row["taxa_sucesso"] == 1.0
        assert row["testes_passaram"] == 5
        assert row["testes_total"] == 5
        assert row["custo_usd"] == pytest.approx(0.07)
        assert row["tokens_entrada"] == 10000

    def test_taxa_sucesso_calculada_de_execution_result(self, tmp_path):
        meta = {
            "experiment_id": "ex1",
            "execution_result": {"passed": 3, "failed": 1, "total": 4},
        }
        (tmp_path / "meta_ex1.json").write_text(json.dumps(meta), encoding="utf-8")
        df = carregar_resultados(tmp_path)
        assert df.iloc[0]["taxa_sucesso"] == pytest.approx(0.75)

    def test_carrega_multiplos_experimentos(self, tmp_path):
        for i in range(3):
            exp_id = f"exp_{i}"
            meta = {
                "experiment_id": exp_id,
                "model": "gemini-3.8-flash",
                "strategy": "agentic",
                "num_iterations": 2,
            }
            (tmp_path / f"meta_{exp_id}.json").write_text(json.dumps(meta), encoding="utf-8")

        df = carregar_resultados(tmp_path)
        assert len(df) == 3

    def test_meta_sem_resultado_correspondente(self, tmp_path):
        meta = {"experiment_id": "sem_resultado", "model": "claude-sonnet-5-5"}
        (tmp_path / "meta_sem_resultado.json").write_text(json.dumps(meta), encoding="utf-8")

        df = carregar_resultados(tmp_path)
        assert len(df) == 1
        assert df.iloc[0]["modelo"] == "claude-sonnet-5-5"

    def test_resultado_sem_meta_correspondente(self, tmp_path):
        resultado = {"experiment_id": "sem_meta", "model": "gemini-3.8-flash"}
        (tmp_path / "resultado_sem_meta.json").write_text(json.dumps(resultado), encoding="utf-8")

        df = carregar_resultados(tmp_path)
        assert len(df) == 1
        assert df.iloc[0]["modelo"] == "gemini-3.8-flash"

    def test_json_invalido_nao_quebra(self, tmp_path):
        (tmp_path / "meta_invalido.json").write_text("{json ruim", encoding="utf-8")
        df = carregar_resultados(tmp_path)
        assert isinstance(df, pd.DataFrame)

    def test_tipos_numericos_convertidos(self, tmp_path):
        meta = {
            "experiment_id": "tipo_test",
            "estimated_cost": "0.05",
            "input_tokens": 10000,
            "duration_seconds": 12.3,
        }
        (tmp_path / "meta_tipo_test.json").write_text(json.dumps(meta), encoding="utf-8")

        df = carregar_resultados(tmp_path)
        assert pd.notna(df.iloc[0]["custo_usd"])
        assert df.iloc[0]["custo_usd"] == pytest.approx(0.05)

    def test_execucao_real_do_runner_e_compativel(self, tmp_path):
        """Valida que os JSONs gerados pelo runner são carregados corretamente."""
        import sys
        sys.path.insert(0, str(tmp_path.parent.parent))
        from unittest.mock import MagicMock
        from app.experiment.runner import executar_experimento

        client = MagicMock()
        client.generate.return_value = {
            "generated_tests": "def test_ok(): pass",
            "input_tokens": 200,
            "output_tokens": 100,
        }
        task = {"id": "T1", "title": "Teste", "description": "Desc"}
        executor = lambda code: {"success": True, "passed": 2, "failed": 0, "total": 2}

        executar_experimento(
            task, client, "claude-sonnet-5-5", "single-shot",
            diretorio_resultados=str(tmp_path),
            execute_tests=executor,
            complexity="baixa",
            repetition=1,
        )

        df = carregar_resultados(tmp_path)
        assert len(df) == 1
        row = df.iloc[0]
        assert row["modelo"] == "claude-sonnet-5-5"
        assert row["estrategia"] == "single-shot"
        assert row["testes_passaram"] == 2
        assert row["taxa_sucesso"] == 1.0
        assert row["tokens_entrada"] == 200
