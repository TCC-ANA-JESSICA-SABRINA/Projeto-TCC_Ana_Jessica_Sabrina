import sys
from pathlib import Path

# Adiciona a raiz do projeto ao path do Python para encontrar a pasta 'app'
sys.path.append(str(Path(__file__).resolve().parent.parent))

import pytest
from app.evaluation.results import _preparar

def test_status_success_registrado_corretamente():
    resultado = {"experiment_id": "EXP-01", "status": "SUCCESS", "error_message": None}
    validado = _preparar(resultado)
    assert validado["status"] == "SUCCESS"
    assert validado["error_message"] is None

def test_status_llm_error_registrado_corretamente():
    resultado = {"experiment_id": "EXP-02", "status": "LLM_ERROR", "error_message": "Rate limit exceeded"}
    validado = _preparar(resultado)
    assert validado["status"] == "LLM_ERROR"
    assert validado["error_message"] == "Rate limit exceeded"

def test_status_timeout_registrado_corretamente():
    resultado = {"experiment_id": "EXP-03", "status": "TIMEOUT", "error_message": "Tempo excedido"}
    validado = _preparar(resultado)
    assert validado["status"] == "TIMEOUT"

def test_status_execution_error_registrado_corretoperatively():
    resultado = {"experiment_id": "EXP-04", "status": "EXECUTION_ERROR", "error_message": "AssertionError no teste"}
    validado = _preparar(resultado)
    assert validado["status"] == "EXECUTION_ERROR"

def test_rejeita_status_invalido():
    resultado = {"experiment_id": "EXP-05", "status": "FALHOU_GERAL"}
    with pytest.raises(ValueError, match="Status deve ser SUCCESS, LLM_ERROR, EXECUTION_ERROR ou TIMEOUT"):
        _preparar(resultado)
        