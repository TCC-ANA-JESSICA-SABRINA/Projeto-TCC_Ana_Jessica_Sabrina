"""Persistência local de resultados; textos fornecidos devem estar sem credenciais."""

import csv
import json
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from math import isfinite
from pathlib import Path
from uuid import uuid4

CAMPOS = (
    "experiment_id", "task_id", "model", "strategy", "duration_seconds",
    "input_tokens", "output_tokens", "total_tokens", "estimated_cost",
    "generated_tests", "repetition", "status", "error_message",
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
    if registro["status"] not in (None, "SUCCESS", "LLM_ERROR", "EXECUTION_ERROR", "TIMEOUT"):
        raise ValueError("status inválido.")
    if registro["repetition"] is not None and (
        isinstance(registro["repetition"], bool)
        or not isinstance(registro["repetition"], int)
        or registro["repetition"] < 1
    ):
        raise ValueError("repetition deve ser inteiro positivo ou None.")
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
                # Não esconder a causa original se a limpeza também falhar.
                pass
        raise OSError(f"Não foi possível gravar resultados em {destino}.") from erro
    return caminho


def salvar_resultado_json(resultado, diretorio="results") -> Path:
    """Salva um mapeamento em novo JSON UTF-8 e retorna seu Path.

    diretorio aceita texto ou Path, relativo ao diretório de execução quando
    relativo; pastas são criadas. Campos ausentes/vazios viram null; custo
    Decimal vira texto sem perda de precisão. Não calcula campos faltantes.
    Cada chamada usa UUID e criação exclusiva, preservando arquivos existentes.
    Tipos inválidos geram TypeError, valores/chaves inválidos ValueError e
    falhas de gravação OSError com a causa original. Textos, inclusive testes
    gerados, devem chegar sem credenciais. A moeda é definida pelo chamador.
    """
    registro = _preparar(resultado)
    return _gravar(diretorio, "resultado", "json", lambda arquivo: json.dump(
        registro, arquivo, ensure_ascii=False, allow_nan=False, indent=2))


def salvar_resultados_csv(resultados, diretorio="results") -> Path:
    """Exporta um iterável de mapeamentos para novo CSV UTF-8 e retorna Path.

    diretorio aceita texto ou Path e é criado quando necessário; o padrão é
    results/ relativo à execução. Usa os campos de CAMPOS como cabeçalho fixo,
    inclusive para coleção vazia. Ausências/vazios viram células vazias; custo
    é texto decimal. Na leitura, converta células vazias para None e números
    para seus tipos do contrato. UUID e modo exclusivo preservam exportações
    anteriores. Não acrescenta linhas a arquivos existentes.
    Valida toda a coleção antes de gravar; TypeError/ValueError indicam dados
    inválidos e OSError indica falha de gravação, preservando a causa original.
    O chamador deve fornecer textos sem credenciais e definir a moeda do custo.
    """
    registros = [_preparar(resultado) for resultado in resultados]

    def escrever(arquivo):
        writer = csv.DictWriter(arquivo, fieldnames=CAMPOS)
        writer.writeheader()
        writer.writerows(registros)

    return _gravar(diretorio, "resultados", "csv", escrever)


def salvar_execucao_organizada(resultado, tarefa, diretorio="results") -> Path:
    """Salva texto bruto e metadados em caminho hier?rquico e exclusivo.

    Cada execu??o recebe pasta pr?pria com repeti??o sequencial e ID ?nico.
    O texto ? escrito diretamente em UTF-8, sem transforma??es de conte?do.
    """
    import re
    import unicodedata

    registro = _preparar(resultado)
    gerado = registro["generated_tests"]

    def slug(valor):
        texto = unicodedata.normalize("NFKD", str(valor or "desconhecido"))
        texto = "".join(c for c in texto if not unicodedata.combining(c))
        texto = re.sub(r"[^a-zA-Z0-9]+", "-", texto).strip("-").lower()
        return texto or "desconhecido"

    modelo = registro["model"] or "desconhecido"
    provedor = "claude" if modelo.lower().startswith("claude-") else (
        "gemini" if modelo.lower().startswith("gemini-") else slug(modelo)
    )
    complexidade = {
        "low": "baixa", "medium": "media", "high": "alta",
        "baixa": "baixa", "media": "media", "m?dia": "media", "alta": "alta",
    }.get(str(tarefa.get("complexity", "")).lower(), slug(tarefa.get("complexity")))
    task_slug = slug(tarefa.get("id", "task"))
    base = Path(diretorio) / provedor / slug(registro["strategy"]) / complexidade
    base.mkdir(parents=True, exist_ok=True)

    repeticao = registro["repetition"] or 1
    nome_base = f"{task_slug}-{complexidade}-run-{repeticao:02d}"
    nome = f"{nome_base}-{registro['experiment_id']}"
    pasta = base / nome
    pasta.mkdir()
    try:
        texto_path = None
        if gerado is not None:
            texto_path = pasta / f"{nome}.txt"
            with texto_path.open("x", encoding="utf-8", newline="") as arquivo:
                arquivo.write(gerado)
        metadados = {
            campo: valor for campo, valor in registro.items()
            if campo != "generated_tests"
        }
        metadados.update({
            "provider": provedor,
            "complexity": complexidade,
            "repetition": repeticao,
            "generated_tests_file": texto_path.name if texto_path else None,
        })
        with (pasta / f"{nome}.metadata.json").open(
            "x", encoding="utf-8", newline=""
        ) as arquivo:
            json.dump(metadados, arquivo, ensure_ascii=False, allow_nan=False, indent=2)
    except OSError:
        # Remove apenas artefatos desta pasta rec?m-criada se a grava??o falhar.
        for artefato in pasta.iterdir():
            artefato.unlink()
        pasta.rmdir()
        raise
    return pasta
