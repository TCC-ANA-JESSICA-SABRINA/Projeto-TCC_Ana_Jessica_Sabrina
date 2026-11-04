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
import re
from pathlib import Path
from typing import Any

import pandas as pd

_RESULTS_DIR = Path(__file__).parent.parent / "results"
_EVALUATIONS_DIR = Path(__file__).parent.parent / "evaluations"

# Mapeamento canônico de complexidade para o dashboard (português)
_COMPLEXIDADE_MAP = {
    "low": "baixa", "medium": "media", "high": "alta",
    "baixa": "baixa", "media": "media", "média": "media", "alta": "alta",
}


def _ler_json(caminho: Path) -> dict[str, Any]:
    try:
        with caminho.open(encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _parsear_saida_pytest(output: str) -> dict[str, Any]:
    """Extrai passed, failed, errors e duration da linha de resumo do pytest.

    Suporta formatos como:
      "38 passed in 6.76s"
      "35 passed in 2.24s"
      "2 failed, 5 passed in 1.23s"
      "1 error in 0.5s"
    Retorna dict com chaves passed, failed, errors, duration_pytest_s.
    Retorna {} se a saída não contiver resumo reconhecível.
    """
    if not output:
        return {}
    passed = 0
    failed = 0
    errors = 0
    duration = None
    m_passed = re.search(r"(\d+) passed", output)
    m_failed = re.search(r"(\d+) failed", output)
    m_error = re.search(r"(\d+) error", output)
    m_duration = re.search(r"in ([\d.]+)s", output)
    if not (m_passed or m_failed or m_error):
        return {}
    if m_passed:
        passed = int(m_passed.group(1))
    if m_failed:
        failed = int(m_failed.group(1))
    if m_error:
        errors = int(m_error.group(1))
    if m_duration:
        try:
            duration = float(m_duration.group(1))
        except ValueError:
            pass
    return {
        "parsed_passed": passed,
        "parsed_failed": failed,
        "parsed_errors": errors,
        "parsed_duration_s": duration,
    }


def _extrair_execucao(execution_result: Any) -> dict[str, Any]:
    """Extrai campos de qualidade do execution_result (vindo de meta_*.json).

    Prioridade:
      1. Campos explícitos passed/failed/total no dict (formato enriquecido).
      2. Parsing da string output (formato legado: apenas {success, output, error}).
      3. Fallback por success booleano quando não há dados de testes.
    Nunca trata zero testes coletados como 100% de aprovação.
    """
    if not isinstance(execution_result, dict):
        return {}

    passed = execution_result.get("passed")
    failed = execution_result.get("failed")
    total  = execution_result.get("total")
    success = execution_result.get("success")
    errors_explicit = execution_result.get("errors")

    # Tenta parsear a saída textual do pytest quando os campos numéricos ausentes
    parsed: dict[str, Any] = {}
    if passed is None or total is None:
        output = execution_result.get("output", "")
        parsed = _parsear_saida_pytest(output or "")
        if parsed:
            passed = parsed["parsed_passed"]
            failed = parsed["parsed_failed"]
            errors_explicit = parsed["parsed_errors"]
            total  = passed + failed + errors_explicit

    passed = int(passed or 0)
    failed = int(failed or 0)
    errors_explicit = int(errors_explicit or 0)
    total  = int(total  or 0)

    if total > 0:
        taxa = passed / total
    elif success is True and not parsed:
        # Apenas quando não há saída de pytest disponível (ex: executor mock)
        taxa = 1.0
    elif success is False and not parsed:
        taxa = 0.0
    else:
        taxa = None

    resultado: dict[str, Any] = {
        "testes_passaram": passed,
        "testes_falharam": failed,
        "testes_erros": errors_explicit,
        "testes_total": total,
        "taxa_sucesso": taxa,
    }
    if parsed and parsed.get("parsed_duration_s") is not None:
        resultado["duracao_pytest_s"] = parsed["parsed_duration_s"]
    return resultado


def _classificar_resultado(
    meta: dict[str, Any],
    exec_campos: dict[str, Any],
) -> dict[str, Any]:
    """Deriva campos de classificação sem modificar os dados históricos.

    Separa:
      resultado_geracao  — se a LLM gerou código válido
      resultado_testes   — resultado da execução do pytest
      resultado_agentic  — diagnóstico da iteração agentic (apenas para estratégia agentic)
    """
    # Geração
    gerados = meta.get("generated_tests") or ""
    if gerados and gerados.strip():
        resultado_geracao = "concluido"
    elif meta.get("execution_result") is None and not gerados:
        resultado_geracao = "falha_geracao"
    else:
        resultado_geracao = "concluido"

    # Resultado dos testes
    passaram = int(exec_campos.get("testes_passaram") or 0)
    falharam = int(exec_campos.get("testes_falharam") or 0)
    erros    = int(exec_campos.get("testes_erros") or 0)
    total    = int(exec_campos.get("testes_total") or 0)
    exec_result = meta.get("execution_result")

    if exec_result is None:
        resultado_testes = "nao_executado"
    elif erros > 0 and passaram == 0 and falharam == 0:
        resultado_testes = "erro_coleta"
    elif total > 0 and falharam == 0 and erros == 0:
        resultado_testes = "todos_passaram"
    elif falharam > 0:
        resultado_testes = "alguns_falharam"
    else:
        resultado_testes = "sem_testes"

    # Resultado agentic
    estrategia = meta.get("strategy", "")
    stop_reason = meta.get("stop_reason", "")
    num_iters = int(meta.get("num_iterations") or 1)

    if estrategia != "agentic":
        resultado_agentic = None
    elif stop_reason == "tests_passed" and num_iters == 1:
        resultado_agentic = "passou_1a_iter"
    elif stop_reason == "tests_passed" and num_iters > 1:
        resultado_agentic = "passou_apos_correcao"
    elif stop_reason == "max_iterations_reached":
        resultado_agentic = "max_iteracoes"
    elif stop_reason == "budget_exceeded":
        resultado_agentic = "interrupcao_orcamento"
    else:
        resultado_agentic = "infra_erro"

    return {
        "resultado_geracao": resultado_geracao,
        "resultado_testes": resultado_testes,
        "resultado_agentic": resultado_agentic,
    }


def _carregar_avaliacoes(evaluations_dir: Path | None = None) -> dict[str, dict]:
    """Lê todas as avaliações humanas de evaluations/ e retorna dict por experiment_id."""
    base = evaluations_dir or _EVALUATIONS_DIR
    base = Path(base)
    avaliacoes: dict[str, dict] = {}
    if not base.exists():
        return avaliacoes
    for arquivo in base.glob("avaliacao_*.json"):
        dados = _ler_json(arquivo)
        exp_id = dados.get("experiment_id")
        if exp_id:
            avaliacoes[exp_id] = dados
    return avaliacoes


def carregar_resultados(results_dir: Path | None = None, evaluations_dir: Path | None = None) -> pd.DataFrame:
    """Lê todos os arquivos meta_*.json e resultado_*.json e retorna DataFrame.

    Retorna DataFrame vazio (com colunas) quando não há arquivos.
    """
    base = results_dir or _RESULTS_DIR
    base = Path(base)
    avaliacoes = _carregar_avaliacoes(evaluations_dir)

    if not base.exists():
        return _dataframe_vazio()

    metas: dict[str, dict] = {}
    resultados: dict[str, dict] = {}

    # Lê meta_*.json (recursivo para incluir results/piloto/meta_*.json com is_pilot: true)
    for arquivo in sorted(base.rglob("meta_*.json")):
        dados = _ler_json(arquivo)
        exp_id = dados.get("experiment_id")
        if exp_id:
            # Preserva o registro mais completo; flat meta tem is_pilot e execution_result
            existente = metas.get(exp_id, {})
            # Prefere o meta que tem execution_result ou is_pilot explícito
            if "execution_result" in dados or "is_pilot" in dados:
                metas[exp_id] = dados
            elif exp_id not in metas:
                metas[exp_id] = dados

    # Lê *.metadata.json hierárquico (formato salvar_execucao_organizada)
    for arquivo in sorted(base.rglob("*.metadata.json")):
        dados = _ler_json(arquivo)
        exp_id = dados.get("experiment_id")
        if exp_id and exp_id not in metas:
            # Detecta piloto pela localização do arquivo
            if "piloto" in str(arquivo).lower() and "is_pilot" not in dados:
                dados["is_pilot"] = True
            metas[exp_id] = dados

    # Lê resultado_*.json (recursivo para incluir results/piloto/resultado_*.json)
    for arquivo in sorted(base.rglob("resultado_*.json")):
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
        classif = _classificar_resultado(meta, exec_campos)

        av = avaliacoes.get(exp_id, {})
        linha: dict[str, Any] = {
            "experimento_id": exp_id,
            "modelo": meta.get("model") or resultado.get("model"),
            "estrategia": meta.get("strategy") or resultado.get("strategy"),
            "tarefa_id": meta.get("task_id") or resultado.get("task_id"),
            "repeticao": meta.get("repetition") or resultado.get("repetition"),
            "complexidade": _COMPLEXIDADE_MAP.get(
                str(meta.get("complexity") or meta.get("complexidade") or "").lower(),
                meta.get("complexity") or meta.get("complexidade"),
            ),
            "esforco": meta.get("effort"),
            "piloto": meta.get("is_pilot", False),
            "status": meta.get("status") or resultado.get("status") or ("SUCCESS" if meta else "sem_meta"),
            "custo_usd": _decimal_or_none(meta.get("estimated_cost") or resultado.get("estimated_cost")),
            "tokens_entrada": meta.get("input_tokens") or resultado.get("input_tokens"),
            "tokens_saida": meta.get("output_tokens") or resultado.get("output_tokens"),
            "tokens_total": meta.get("total_tokens") or resultado.get("total_tokens"),
            "tempo_execucao_s": meta.get("duration_seconds") or resultado.get("duration_seconds"),
            "iteracoes": meta.get("num_iterations", 1),
            "num_chamadas": meta.get("num_calls", 1),
            "stop_reason": meta.get("stop_reason"),
            "testes_gerados": resultado.get("generated_tests"),
            "avaliacao_media": av.get("media"),
            "avaliacao_regras": av.get("regras_negocio"),
            "avaliacao_cenarios": av.get("cenarios"),
            "avaliacao_correcao": av.get("correcao"),
            "avaliacao_eficacia": av.get("execucao_eficacia"),
            **exec_campos,
            **classif,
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
                 "testes_passaram", "testes_falharam", "testes_erros", "testes_total", "taxa_sucesso",
                 "duracao_pytest_s",
                 "avaliacao_media", "avaliacao_regras", "avaliacao_cenarios",
                 "avaliacao_correcao", "avaliacao_eficacia"]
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
        "testes_gerados", "testes_passaram", "testes_falharam", "testes_erros", "testes_total",
        "taxa_sucesso", "duracao_pytest_s",
        "resultado_geracao", "resultado_testes", "resultado_agentic",
        "avaliacao_media", "avaliacao_regras", "avaliacao_cenarios",
        "avaliacao_correcao", "avaliacao_eficacia",
    ]
    return pd.DataFrame(columns=colunas)
