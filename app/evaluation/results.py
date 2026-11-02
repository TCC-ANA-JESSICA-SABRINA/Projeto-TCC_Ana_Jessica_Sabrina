"""Persistência local de resultados; textos fornecidos devem estar sem credenciais."""

import csv
import json
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from math import isfinite
from pathlib import Path
from uuid import uuid4

STATUS_VALIDOS = (None, "SUCCESS", "LLM_ERROR", "EXECUTION_ERROR", "TIMEOUT")

CAMPOS = (
    "experiment_id", "task_id", "model", "strategy", "duration_seconds",
    "input_tokens", "output_tokens", "total_tokens", "estimated_cost",
    "generated_tests", "status", "error_message",
)


def _preparar(resultado):
    if not isinstance(resultado, Mapping):
        raise TypeError("O resultado deve ser um mapeamento.")
    if any(campo not in CAMPOS for campo in resultado):
        raise ValueError("O resultado contém campos não previstos no contrato.")
    registro = {campo: resultado.get(campo) for campo in CAMPOS}
    for campo, valor in registro.items():
        if isinstance(valor, str) and valor == "":
            registro[campo] = None
    for campo in ("experiment_id", "task_id", "model", "strategy", "generated_tests", "status", "error_message"):
        valor = registro[campo]
        if valor is not None and not isinstance(valor, str):
            raise TypeError(f"{campo} deve ser texto ou None.")
    if registro["strategy"] not in (None, "single-shot", "agentic"):
        raise ValueError("strategy deve ser single-shot ou agentic.")
    if registro["status"] not in STATUS_VALIDOS:
        raise ValueError("Status deve ser SUCCESS, LLM_ERROR, EXECUTION_ERROR ou TIMEOUT")
    for campo in ("input_tokens", "output_tokens", "total_tokens"):
        valor = registro[campo]
        if valor is not None:
            if isinstance(valor, bool) or not isinstance(valor, int):
                raise TypeError(f"{campo} deve ser inteiro ou None.")
            if valor < 0:
                raise ValueError(f"{campo} não pode ser negativo.")
    valor = registro["duration_seconds"]
    if valor is not None:
        if isinstance(valor, bool) or not isinstance(valor, (int, float)):
            raise TypeError("duration_seconds deve ser int, float ou None.")
        try:
            valido = isfinite(valor) and valor >= 0
        except OverflowError:
            valido = False
        if not valido:
            raise ValueError("duration_seconds deve ser finito e não negativo.")
    valor = registro["estimated_cost"]
    if valor is not None:
        if not isinstance(valor, (str, Decimal)):
            raise TypeError("estimated_cost deve ser texto decimal, Decimal ou None.")
        try:
            custo = Decimal(valor)
        except InvalidOperation as erro:
            raise ValueError("estimated_cost deve representar um decimal.") from erro
        if not custo.is_finite() or custo < 0:
            raise ValueError("estimated_cost deve ser finito e não negativo.")
        registro["estimated_cost"] = str(custo)
    return registro


def _gravar(diretorio, prefixo, extensao, escrever):
    destino = Path(diretorio)
    caminho = None
    criado = False
    try:
        destino.mkdir(parents=True, exist_ok=True)
        while True:
            caminho = destino / f"{prefixo}_{uuid4().hex}.{extensao}"
            try:
                arquivo = caminho.open("x", encoding="utf-8", newline="")
            except FileExistsError:
                continue
            criado = True
            break
        with arquivo:
            escrever(arquivo)
    except OSError as erro:
        if criado:
            try:
                caminho.unlink()
            except OSError:
                pass
        raise OSError(f"Não foi possível gravar resultados em {destino}.") from erro
    return caminho


def salvar_resultado_json(resultado, diretorio="results") -> Path:
    registro = _preparar(resultado)
    return _gravar(diretorio, "resultado", "json", lambda arquivo: json.dump(
        registro, arquivo, ensure_ascii=False, allow_nan=False, indent=2))


def salvar_resultados_csv(resultados, diretorio="results") -> Path:
    registros = [_preparar(resultado) for resultado in resultados]

    def escrever(arquivo):
        writer = csv.DictWriter(arquivo, fieldnames=CAMPOS)
        writer.writeheader()
        writer.writerows(registros)

    return _gravar(diretorio, "resultados", "csv", escrever)


def salvar_avaliacao_json(avaliacao, diretorio="evaluations") -> Path:
    """Valida, calcula a média e salva a avaliação humana em um JSON."""
    if not isinstance(avaliacao, Mapping):
        raise TypeError("A avaliação deve ser um dicionário.")
        
    if "experiment_id" not in avaliacao:
        raise ValueError("A avaliação deve conter o experiment_id.")
        
    criterios = ["regras_negocio", "cenarios", "correcao", "execucao_eficacia"]
    
    for criterio in criterios:
        if criterio not in avaliacao:
            raise ValueError(f"O critério '{criterio}' é obrigatório.")
        valor = avaliacao[criterio]
        if not isinstance(valor, (int, float)) or not (0 <= valor <= 5):
            raise ValueError(f"O valor de '{criterio}' deve estar entre 0 e 5. Recebido: {valor}")
            
    soma = sum(avaliacao[criterio] for criterio in criterios)
    media = soma / len(criterios)
    avaliacao["media"] = round(media, 2)
    
    return _gravar(diretorio, f"avaliacao_{avaliacao['experiment_id']}", "json", lambda arquivo: json.dump(
        avaliacao, arquivo, ensure_ascii=False, allow_nan=False, indent=2))