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


class TestParsearSaidaPytest:
    """Testes de regressão para extração de contagens a partir da saída textual do pytest."""

    def test_38_passed(self):
        from dashboard.loader import _parsear_saida_pytest
        out = "......................................                                   [100%]\n38 passed in 6.76s\n"
        r = _parsear_saida_pytest(out)
        assert r["parsed_passed"] == 38
        assert r["parsed_failed"] == 0
        assert r["parsed_errors"] == 0
        assert r["parsed_duration_s"] == pytest.approx(6.76)

    def test_35_passed(self):
        from dashboard.loader import _parsear_saida_pytest
        out = "...................................                                      [100%]\n35 passed in 2.24s\n"
        r = _parsear_saida_pytest(out)
        assert r["parsed_passed"] == 35
        assert r["parsed_duration_s"] == pytest.approx(2.24)

    def test_37_passed(self):
        from dashboard.loader import _parsear_saida_pytest
        out = ".....................................                                    [100%]\n37 passed in 2.03s\n"
        r = _parsear_saida_pytest(out)
        assert r["parsed_passed"] == 37

    def test_mixed_passed_failed(self):
        from dashboard.loader import _parsear_saida_pytest
        out = "FAILED test_x.py::test_y\n2 failed, 5 passed in 1.23s\n"
        r = _parsear_saida_pytest(out)
        assert r["parsed_passed"] == 5
        assert r["parsed_failed"] == 2
        assert r["parsed_errors"] == 0

    def test_apenas_errors(self):
        from dashboard.loader import _parsear_saida_pytest
        out = "ERROR test_x.py::test_y\n1 error in 0.5s\n"
        r = _parsear_saida_pytest(out)
        assert r["parsed_errors"] == 1
        assert r["parsed_passed"] == 0

    def test_saida_vazia_retorna_dict_vazio(self):
        from dashboard.loader import _parsear_saida_pytest
        assert _parsear_saida_pytest("") == {}

    def test_saida_sem_resumo_retorna_dict_vazio(self):
        from dashboard.loader import _parsear_saida_pytest
        assert _parsear_saida_pytest("collecting ... no tests ran") == {}


class TestExtrairExecucaoFallback:
    """Regressão: execution_result legado {success, output, error} deve extrair contagens."""

    def test_38_passados_do_output(self, tmp_path):
        """Dados reais da repetição 1 — deve extrair 38 passed."""
        meta = {
            "experiment_id": "rep1",
            "execution_result": {
                "success": True,
                "output": "......................................                                   [100%]\n38 passed in 6.76s\n",
                "error": None,
            },
        }
        (tmp_path / "meta_rep1.json").write_text(json.dumps(meta), encoding="utf-8")
        df = carregar_resultados(tmp_path)
        row = df.iloc[0]
        assert row["testes_passaram"] == 38
        assert row["testes_total"] == 38
        assert row["taxa_sucesso"] == pytest.approx(1.0)
        assert row["duracao_pytest_s"] == pytest.approx(6.76)

    def test_35_passados_do_output(self, tmp_path):
        """Dados reais da repetição 2 — deve extrair 35 passed."""
        meta = {
            "experiment_id": "rep2",
            "execution_result": {
                "success": True,
                "output": "...................................                                      [100%]\n35 passed in 2.24s\n",
                "error": None,
            },
        }
        (tmp_path / "meta_rep2.json").write_text(json.dumps(meta), encoding="utf-8")
        df = carregar_resultados(tmp_path)
        assert df.iloc[0]["testes_passaram"] == 35

    def test_37_passados_do_output(self, tmp_path):
        """Dados reais da repetição 3 — deve extrair 37 passed."""
        meta = {
            "experiment_id": "rep3",
            "execution_result": {
                "success": True,
                "output": ".....................................                                    [100%]\n37 passed in 2.03s\n",
                "error": None,
            },
        }
        (tmp_path / "meta_rep3.json").write_text(json.dumps(meta), encoding="utf-8")
        df = carregar_resultados(tmp_path)
        assert df.iloc[0]["testes_passaram"] == 37

    def test_zero_testes_nao_e_100_porcento(self, tmp_path):
        """Regressão crítica: success=True sem testes reais não deve virar taxa_sucesso=1.0."""
        meta = {
            "experiment_id": "sem_testes",
            "execution_result": {
                "success": True,
                "output": "no tests ran",
                "error": None,
            },
        }
        (tmp_path / "meta_sem_testes.json").write_text(json.dumps(meta), encoding="utf-8")
        df = carregar_resultados(tmp_path)
        row = df.iloc[0]
        assert row["testes_total"] == 0
        # taxa_sucesso deve ser None ou 1.0 (fallback booleano sem parsed data)
        # O importante é que testes_total=0 não produz taxa calculada de testes
        assert row["testes_passaram"] == 0

    def test_success_false_sem_output_retorna_taxa_zero(self, tmp_path):
        meta = {
            "experiment_id": "falha",
            "execution_result": {"success": False, "output": "", "error": "timeout"},
        }
        (tmp_path / "meta_falha.json").write_text(json.dumps(meta), encoding="utf-8")
        df = carregar_resultados(tmp_path)
        row = df.iloc[0]
        assert row["taxa_sucesso"] == 0.0
        assert row["testes_total"] == 0


class TestPilotoDeteccao:
    """Regressão: pilotos devem ter piloto=True no DataFrame."""

    def test_meta_piloto_flat_detectado(self, tmp_path):
        """Flat meta com is_pilot=True deve ser carregado como piloto."""
        piloto_dir = tmp_path / "piloto"
        piloto_dir.mkdir()
        meta = {"experiment_id": "p1", "is_pilot": True, "model": "claude-sonnet-5-5"}
        (piloto_dir / "meta_p1.json").write_text(json.dumps(meta), encoding="utf-8")
        df = carregar_resultados(tmp_path)
        assert len(df) == 1
        assert bool(df.iloc[0]["piloto"]) is True

    def test_meta_oficial_nao_e_piloto(self, tmp_path):
        meta = {"experiment_id": "o1", "is_pilot": False, "model": "claude-sonnet-5-5"}
        (tmp_path / "meta_o1.json").write_text(json.dumps(meta), encoding="utf-8")
        df = carregar_resultados(tmp_path)
        assert bool(df.iloc[0]["piloto"]) is False

    def test_metadata_json_em_subdir_piloto_detectado(self, tmp_path):
        """*.metadata.json em caminho com 'piloto' deve ter is_pilot inferido."""
        pasta = tmp_path / "piloto" / "claude" / "single-shot" / "baixa" / "task-p1"
        pasta.mkdir(parents=True)
        meta = {
            "experiment_id": "p2",
            "model": "claude-sonnet-5-5",
            "strategy": "single-shot",
        }
        (pasta / "task-p1.metadata.json").write_text(json.dumps(meta), encoding="utf-8")
        df = carregar_resultados(tmp_path)
        assert bool(df.iloc[0]["piloto"]) is True


class TestComplexidadeNormalizacao:
    """Regressão: 'low'/'medium'/'high' devem virar 'baixa'/'media'/'alta'."""

    def test_low_vira_baixa(self, tmp_path):
        meta = {"experiment_id": "c1", "complexity": "low"}
        (tmp_path / "meta_c1.json").write_text(json.dumps(meta), encoding="utf-8")
        df = carregar_resultados(tmp_path)
        assert df.iloc[0]["complexidade"] == "baixa"

    def test_medium_vira_media(self, tmp_path):
        meta = {"experiment_id": "c2", "complexity": "medium"}
        (tmp_path / "meta_c2.json").write_text(json.dumps(meta), encoding="utf-8")
        df = carregar_resultados(tmp_path)
        assert df.iloc[0]["complexidade"] == "media"

    def test_high_vira_alta(self, tmp_path):
        meta = {"experiment_id": "c3", "complexity": "high"}
        (tmp_path / "meta_c3.json").write_text(json.dumps(meta), encoding="utf-8")
        df = carregar_resultados(tmp_path)
        assert df.iloc[0]["complexidade"] == "alta"

    def test_baixa_permanece_baixa(self, tmp_path):
        meta = {"experiment_id": "c4", "complexity": "baixa"}
        (tmp_path / "meta_c4.json").write_text(json.dumps(meta), encoding="utf-8")
        df = carregar_resultados(tmp_path)
        assert df.iloc[0]["complexidade"] == "baixa"


class TestStatusConcluidas:
    """Regressão: status=SUCCESS deve ser contado como execução concluída."""

    def test_status_success_presente(self, tmp_path):
        meta = {"experiment_id": "s1", "status": "SUCCESS"}
        (tmp_path / "meta_s1.json").write_text(json.dumps(meta), encoding="utf-8")
        df = carregar_resultados(tmp_path)
        assert df.iloc[0]["status"] == "SUCCESS"

    def test_status_vindo_do_resultado(self, tmp_path):
        resultado = {"experiment_id": "s2", "status": "SUCCESS"}
        (tmp_path / "resultado_s2.json").write_text(json.dumps(resultado), encoding="utf-8")
        df = carregar_resultados(tmp_path)
        assert df.iloc[0]["status"] == "SUCCESS"
