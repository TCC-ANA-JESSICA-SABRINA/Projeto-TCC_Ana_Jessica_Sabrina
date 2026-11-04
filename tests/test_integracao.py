"""Testes de integração das funcionalidades dos PRs #15, #17 e #18.

Cobre: 3 repetições, armazenamento organizado, avaliação humana, status/error_message.
Sem chamadas reais à API.
"""

import json
import pytest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock

from app.evaluation.results import (
    salvar_avaliacao_json,
    salvar_execucao_organizada,
    CAMPOS,
)
from app.experiment.runner import executar_experimento
from dashboard.loader import carregar_resultados


TAREFA = {"id": "TASK-001", "title": "Teste", "description": "Desc", "complexity": "low"}
MODEL = "claude-sonnet-5-5"


class FakeClient:
    def __init__(self, input_tokens=100, output_tokens=30):
        self.calls = 0
        self._input = input_tokens
        self._output = output_tokens

    def generate(self, task, previous_tests=None, execution_feedback=None):
        self.calls += 1
        return {
            "generated_tests": f"# rep {self.calls}",
            "input_tokens": self._input,
            "output_tokens": self._output,
        }


# ---------------------------------------------------------------------------
# PR #17 — 3 repetições
# ---------------------------------------------------------------------------

class TestTresRepeticoes:
    def test_repeticao_registrada_no_resultado(self):
        client = FakeClient()
        with TemporaryDirectory() as tmp:
            r = executar_experimento(
                TAREFA, client, MODEL, "single-shot",
                diretorio_resultados=tmp,
                execute_tests=lambda _: {"success": True},
                repetition=2,
            )
        assert r["repetition"] == 2

    def test_tres_repeticoes_independentes(self):
        """Três chamadas a executar_experimento geram experiment_ids distintos."""
        ids = []
        for rep in range(1, 4):
            client = FakeClient()
            with TemporaryDirectory() as tmp:
                r = executar_experimento(
                    TAREFA, client, MODEL, "single-shot",
                    diretorio_resultados=tmp,
                    execute_tests=lambda _: {"success": True},
                    repetition=rep,
                )
            ids.append(r["experiment_id"])
        assert len(set(ids)) == 3, "Cada repetição deve ter experiment_id único"

    def test_repeticao_none_aceita(self):
        client = FakeClient()
        with TemporaryDirectory() as tmp:
            r = executar_experimento(
                TAREFA, client, MODEL, "single-shot",
                diretorio_resultados=tmp,
                execute_tests=lambda _: {"success": True},
            )
        assert r.get("repetition") is None


# ---------------------------------------------------------------------------
# PR #15 — armazenamento organizado
# ---------------------------------------------------------------------------

class TestArmazenamentoOrganizado:
    def test_cria_pasta_hierarquica(self):
        registro = {
            "experiment_id": "abc123",
            "task_id": "TASK-001",
            "model": "claude-sonnet-5-5",
            "strategy": "single-shot",
            "duration_seconds": 1.0,
            "input_tokens": 100,
            "output_tokens": 30,
            "total_tokens": 130,
            "estimated_cost": "0.001",
            "generated_tests": "def test_x(): pass",
            "status": "SUCCESS",
            "error_message": None,
            "repetition": 1,
        }
        tarefa = {"id": "TASK-001", "complexity": "low"}
        with TemporaryDirectory() as tmp:
            pasta = salvar_execucao_organizada(registro, tarefa, tmp)
            assert pasta.exists()
            # Deve estar em results/claude/single-shot/baixa/...
            assert "claude" in str(pasta)
            assert "single-shot" in str(pasta)
            assert "baixa" in str(pasta)
            # Deve conter .txt e .metadata.json
            txts = list(pasta.glob("*.txt"))
            metas = list(pasta.glob("*.metadata.json"))
            assert len(txts) == 1
            assert len(metas) == 1
            # Preserva código original
            assert txts[0].read_text(encoding="utf-8") == "def test_x(): pass"

    def test_gemini_em_pasta_gemini(self):
        registro = {
            "experiment_id": "gem1",
            "model": "gemini-3.8-flash",
            "strategy": "agentic",
            "task_id": "T1",
            "duration_seconds": 0.5,
            "input_tokens": 50,
            "output_tokens": 20,
            "total_tokens": 70,
            "estimated_cost": "0",
            "generated_tests": None,
            "status": "LLM_ERROR",
            "error_message": "API error",
            "repetition": 2,
        }
        tarefa = {"id": "T1", "complexity": "high"}
        with TemporaryDirectory() as tmp:
            pasta = salvar_execucao_organizada(registro, tarefa, tmp)
            assert "gemini" in str(pasta)
            assert "agentic" in str(pasta)
            assert "alta" in str(pasta)

    def test_sem_testes_gerados_nao_cria_txt(self):
        registro = {
            "experiment_id": "notxt1",
            "model": "claude-sonnet-5-5",
            "strategy": "single-shot",
            "task_id": "T1",
            "duration_seconds": 0.1,
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "estimated_cost": "0",
            "generated_tests": None,
            "status": "LLM_ERROR",
            "error_message": "failed",
            "repetition": 1,
        }
        tarefa = {"id": "T1", "complexity": "medium"}
        with TemporaryDirectory() as tmp:
            pasta = salvar_execucao_organizada(registro, tarefa, tmp)
            txts = list(pasta.glob("*.txt"))
            assert len(txts) == 0

    def test_runner_cria_pasta_hierarquica(self):
        """executar_experimento deve criar tanto resultado_*.json quanto pasta organizada."""
        client = FakeClient()
        with TemporaryDirectory() as tmp:
            executar_experimento(
                TAREFA, client, MODEL, "single-shot",
                diretorio_resultados=tmp,
                execute_tests=lambda _: {"success": True},
                repetition=1,
                complexity="low",
            )
            flat_jsons = list(Path(tmp).glob("resultado_*.json"))
            meta_jsons = list(Path(tmp).glob("meta_*.json"))
            organized_txts = list(Path(tmp).rglob("*.txt"))
            assert len(flat_jsons) >= 1
            assert len(meta_jsons) >= 1
            assert len(organized_txts) >= 1


# ---------------------------------------------------------------------------
# PR #18 — avaliação humana
# ---------------------------------------------------------------------------

class TestAvaliacaoHumana:
    def test_salva_avaliacao_completa(self):
        avaliacao = {
            "experiment_id": "exp-av-1",
            "regras_negocio": 4.5,
            "cenarios": 3.0,
            "correcao": 5.0,
            "execucao_eficacia": 4.0,
        }
        with TemporaryDirectory() as tmp:
            caminho = salvar_avaliacao_json(avaliacao, tmp)
            assert caminho.exists()
            dados = json.loads(caminho.read_text(encoding="utf-8"))
        assert dados["media"] == pytest.approx(round((4.5 + 3.0 + 5.0 + 4.0) / 4, 2))
        assert dados["experiment_id"] == "exp-av-1"

    def test_calcula_media_corretamente(self):
        avaliacao = {
            "experiment_id": "av2",
            "regras_negocio": 5,
            "cenarios": 5,
            "correcao": 5,
            "execucao_eficacia": 5,
        }
        with TemporaryDirectory() as tmp:
            caminho = salvar_avaliacao_json(avaliacao, tmp)
            dados = json.loads(caminho.read_text(encoding="utf-8"))
        assert dados["media"] == 5.0

    def test_rejeita_nota_fora_do_intervalo(self):
        avaliacao = {
            "experiment_id": "av3",
            "regras_negocio": 6,
            "cenarios": 3,
            "correcao": 3,
            "execucao_eficacia": 3,
        }
        with TemporaryDirectory() as tmp:
            with pytest.raises(ValueError, match="regras_negocio"):
                salvar_avaliacao_json(avaliacao, tmp)

    def test_rejeita_criterio_ausente(self):
        avaliacao = {
            "experiment_id": "av4",
            "regras_negocio": 4,
            "cenarios": 4,
            "correcao": 4,
            # execucao_eficacia ausente
        }
        with TemporaryDirectory() as tmp:
            with pytest.raises(ValueError, match="execucao_eficacia"):
                salvar_avaliacao_json(avaliacao, tmp)

    def test_rejeita_sem_experiment_id(self):
        avaliacao = {
            "regras_negocio": 4, "cenarios": 4,
            "correcao": 4, "execucao_eficacia": 4,
        }
        with TemporaryDirectory() as tmp:
            with pytest.raises(ValueError, match="experiment_id"):
                salvar_avaliacao_json(avaliacao, tmp)

    def test_sobrescreve_avaliacao_existente(self):
        """Avaliações humanas podem ser corrigidas; sobrescrita é permitida."""
        avaliacao1 = {
            "experiment_id": "av5",
            "regras_negocio": 2, "cenarios": 2, "correcao": 2, "execucao_eficacia": 2,
        }
        avaliacao2 = {
            "experiment_id": "av5",
            "regras_negocio": 5, "cenarios": 5, "correcao": 5, "execucao_eficacia": 5,
        }
        with TemporaryDirectory() as tmp:
            salvar_avaliacao_json(avaliacao1, tmp)
            salvar_avaliacao_json(avaliacao2, tmp)
            arquivos = list(Path(tmp).glob("avaliacao_av5.json"))
            assert len(arquivos) == 1
            dados = json.loads(arquivos[0].read_text(encoding="utf-8"))
        assert dados["media"] == 5.0


# ---------------------------------------------------------------------------
# Dashboard — compatibilidade com nova estrutura
# ---------------------------------------------------------------------------

class TestDashboardCompatibilidade:
    def test_le_metadata_hierarquico(self):
        """Dashboard deve ler *.metadata.json criados por salvar_execucao_organizada."""
        registro = {
            "experiment_id": "dash1",
            "model": "claude-sonnet-5-5",
            "strategy": "single-shot",
            "task_id": "T1",
            "duration_seconds": 1.0,
            "input_tokens": 100,
            "output_tokens": 30,
            "total_tokens": 130,
            "estimated_cost": "0.001",
            "generated_tests": "def test_x(): pass",
            "status": "SUCCESS",
            "error_message": None,
            "repetition": 1,
        }
        tarefa = {"id": "T1", "complexity": "low"}
        with TemporaryDirectory() as tmp:
            salvar_execucao_organizada(registro, tarefa, tmp)
            df = carregar_resultados(Path(tmp))
        assert len(df) == 1
        assert df.iloc[0]["modelo"] == "claude-sonnet-5-5"
        assert df.iloc[0]["repeticao"] == 1

    def test_le_avaliacao_humana(self):
        """Dashboard deve exibir avaliação_media quando disponível."""
        with TemporaryDirectory() as tmp_res, TemporaryDirectory() as tmp_av:
            # Cria meta_*.json flat
            meta = {
                "experiment_id": "dash2",
                "model": "gemini-3.8-flash",
                "strategy": "agentic",
            }
            (Path(tmp_res) / "meta_dash2.json").write_text(
                json.dumps(meta), encoding="utf-8"
            )
            # Cria avaliação
            avaliacao = {
                "experiment_id": "dash2",
                "regras_negocio": 4, "cenarios": 3,
                "correcao": 5, "execucao_eficacia": 4,
            }
            salvar_avaliacao_json(avaliacao, tmp_av)

            df = carregar_resultados(Path(tmp_res), Path(tmp_av))
        assert len(df) == 1
        assert df.iloc[0]["avaliacao_media"] == pytest.approx((4 + 3 + 5 + 4) / 4)

    def test_sem_duplicidade_flat_e_hierarquico(self):
        """Runner salva flat (meta_*.json) E hierárquico (*.metadata.json);
        dashboard deve contabilizar UMA única execução por experiment_id."""
        client = FakeClient()
        with TemporaryDirectory() as tmp:
            r = executar_experimento(
                TAREFA, client, MODEL, "single-shot",
                diretorio_resultados=tmp,
                execute_tests=lambda _: {"success": True, "passed": 1, "failed": 0, "total": 1},
                repetition=1,
                complexity="low",
            )
            exp_id = r["experiment_id"]
            # Confirma que runner criou os dois formatos
            flat_metas = list(Path(tmp).glob("meta_*.json"))
            hier_metas = list(Path(tmp).rglob("*.metadata.json"))
            assert len(flat_metas) >= 1, "deve existir meta_*.json flat"
            assert len(hier_metas) >= 1, "deve existir *.metadata.json hierárquico"

            df = carregar_resultados(Path(tmp))

        # Apenas uma linha, mesmo com dois formatos persistidos
        assert len(df) == 1, f"esperado 1 linha, obtido {len(df)}"
        assert df.iloc[0]["experimento_id"] == exp_id

    def test_runner_compativel_com_dashboard(self):
        """JSONs gerados pelo runner devem ser lidos corretamente pelo dashboard."""
        client = FakeClient()
        with TemporaryDirectory() as tmp:
            executar_experimento(
                TAREFA, client, MODEL, "single-shot",
                diretorio_resultados=tmp,
                execute_tests=lambda _: {"success": True, "passed": 2, "failed": 0, "total": 2},
                repetition=3,
                complexity="low",
            )
            df = carregar_resultados(Path(tmp))
        assert len(df) >= 1
        row = df.iloc[0]
        assert row["modelo"] == MODEL
        assert row["estrategia"] == "single-shot"
        assert row["tokens_entrada"] == 100
