"""Lê arquivos de resultados e retorna DataFrame consolidado.

Lê meta_*.json (campos estendidos do TCC) e resultado_*.json (schema Sabrina/Jessica)
de results/, combinando os dados em um único DataFrame pandas.

Os campos dos JSONs seguem o schema do runner (inglês):
  meta_*.json    — experiment_id, task_id, model, strategy, complexity, repetition,
                   effort, is_pilot, duration_seconds, input_tokens, output_tokens,
                   estimated_cost, num_iterations, stop_reason, execution_result, ...
  resultado_*.json — experiment_id, task_id, model, strategy, generated_tests, ...
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

_RESULTS_DIR = Path(__file__).parent.parent / "results"


def _ler_json(caminho: Path) -> dict[str, Any]:
    try:
        with caminho.open(encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _extrair_execucao(execution_result: Any) -> dict[str, Any]:
    """Extrai campos de qualidade do execution_result (vindo de meta_*.json)."""
    if not isinstance(execution_result, dict):
        return {}
    passed = execution_result.get("passed", 0) or 0
    failed = execution_result.get("failed", 0) or 0
    total = execution_result.get("total", 0) or 0
    success = execution_result.get("success")
    if total > 0:
        taxa = passed / total
    elif success is True:
        taxa = 1.0
    elif success is False:
        taxa = 0.0
    else:
        taxa = None
    return {
        "testes_passaram": int(passed),
        "testes_falharam": int(failed),
        "testes_total": int(total),
        "taxa_sucesso": taxa,
    }


def carregar_resultados(results_dir: Path | None = None) -> pd.DataFrame:
    """Lê todos os arquivos meta_*.json e resultado_*.json e retorna DataFrame.

    Retorna DataFrame vazio (com colunas) quando não há arquivos.
    """
    base = results_dir or _RESULTS_DIR
    base = Path(base)

    if not base.exists():
        return _dataframe_vazio()

    metas: dict[str, dict] = {}
    resultados: dict[str, dict] = {}

    for arquivo in sorted(base.glob("meta_*.json")):
        dados = _ler_json(arquivo)
        exp_id = dados.get("experiment_id")
        if exp_id:
            metas[exp_id] = dados

    for arquivo in sorted(base.glob("resultado_*.json")):
        dados = _ler_json(arquivo)
        exp_id = dados.get("experiment_id")
        if exp_id:
            resultados[exp_id] = dados

    todos_ids = sorted(set(metas) | set(resultados))
    if not todos_ids:
        return _dataframe_vazio()

    linhas = []
    for exp_id in todos_ids:
        meta = metas.get(exp_id, {})
        resultado = resultados.get(exp_id, {})

        exec_res = meta.get("execution_result")
        exec_campos = _extrair_execucao(exec_res)

        linha: dict[str, Any] = {
            "experimento_id": exp_id,
            "modelo": meta.get("model") or resultado.get("model"),
            "estrategia": meta.get("strategy") or resultado.get("strategy"),
            "tarefa_id": meta.get("task_id") or resultado.get("task_id"),
            "repeticao": meta.get("repetition"),
            "complexidade": meta.get("complexity"),
            "esforco": meta.get("effort"),
            "piloto": meta.get("is_pilot", False),
            "status": "concluido" if meta else "sem_meta",
            "custo_usd": _decimal_or_none(meta.get("estimated_cost") or resultado.get("estimated_cost")),
            "tokens_entrada": meta.get("input_tokens") or resultado.get("input_tokens"),
            "tokens_saida": meta.get("output_tokens") or resultado.get("output_tokens"),
            "tokens_total": meta.get("total_tokens") or resultado.get("total_tokens"),
            "tempo_execucao_s": meta.get("duration_seconds") or resultado.get("duration_seconds"),
            "iteracoes": meta.get("num_iterations", 1),
            "num_chamadas": meta.get("num_calls", 1),
            "stop_reason": meta.get("stop_reason"),
            "testes_gerados": resultado.get("generated_tests"),
            **exec_campos,
        }
        linhas.append(linha)

    df = pd.DataFrame(linhas)
    df = _normalizar_tipos(df)
    return df


def _decimal_or_none(valor: Any) -> float | None:
    if valor is None:
        return None
    try:
        return float(valor)
    except (TypeError, ValueError):
        return None


def _normalizar_tipos(df: pd.DataFrame) -> pd.DataFrame:
    numericos = ["custo_usd", "tokens_entrada", "tokens_saida", "tokens_total",
                 "tempo_execucao_s", "iteracoes", "num_chamadas",
                 "testes_passaram", "testes_falharam", "testes_total", "taxa_sucesso"]
    for col in numericos:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


def _dataframe_vazio() -> pd.DataFrame:
    colunas = [
        "experimento_id", "modelo", "estrategia", "tarefa_id", "repeticao",
        "complexidade", "esforco", "piloto", "status",
        "custo_usd", "tokens_entrada", "tokens_saida", "tokens_total",
        "tempo_execucao_s", "iteracoes", "num_chamadas", "stop_reason",
        "testes_gerados", "testes_passaram", "testes_falharam", "testes_total", "taxa_sucesso",
    ]
    return pd.DataFrame(columns=colunas)
