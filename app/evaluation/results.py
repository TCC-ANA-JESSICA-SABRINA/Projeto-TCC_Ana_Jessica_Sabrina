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
    "generated_tests", "status", "error_message", "repetition",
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
        raise ValueError("status deve ser SUCCESS, LLM_ERROR, EXECUTION_ERROR, TIMEOUT ou None.")
    repetition = registro["repetition"]
    if repetition is not None:
        if isinstance(repetition, bool) or not isinstance(repetition, int) or repetition < 1:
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


def salvar_avaliacao_json(avaliacao, diretorio="evaluations") -> Path:
    """Valida, calcula a média e salva a avaliação humana em um JSON.

    Critérios obrigatórios: regras_negocio, cenarios, correcao, execucao_eficacia.
    Cada critério deve ter nota entre 0 e 5. A média é calculada e adicionada.
    """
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

    registro = dict(avaliacao)
    soma = sum(registro[c] for c in criterios)
    registro["media"] = round(soma / len(criterios), 2)

    destino = Path(diretorio)
    destino.mkdir(parents=True, exist_ok=True)
    exp_id = registro["experiment_id"]
    caminho = destino / f"avaliacao_{exp_id}.json"
    # Permite sobrescrever: a avaliação humana pode ser corrigida.
    with caminho.open("w", encoding="utf-8") as f:
        json.dump(registro, f, ensure_ascii=False, allow_nan=False, indent=2)
    return caminho


def salvar_execucao_organizada(resultado, tarefa, diretorio="results") -> Path:
    """Salva texto gerado e metadados em estrutura hierárquica por provider/estratégia/complexidade.

    Estrutura: results/<provider>/<strategy>/<complexidade>/<nome_pasta>/
      - <nome>.txt           : código gerado pela LLM (preservado sem transformações)
      - <nome>.metadata.json : metadados da execução (sem o campo generated_tests)

    O nome_pasta inclui task_slug, complexidade, repetição e experiment_id para garantir
    unicidade e rastreabilidade. Lança OSError com limpeza em caso de falha parcial.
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
    if modelo.lower().startswith("claude-"):
        provedor = "claude"
    elif modelo.lower().startswith("gemini-"):
        provedor = "gemini"
    else:
        provedor = slug(modelo)

    complexidade_map = {
        "low": "baixa", "medium": "media", "high": "alta",
        "baixa": "baixa", "media": "media", "média": "media", "alta": "alta",
    }
    complexidade = complexidade_map.get(
        str(tarefa.get("complexity", "")).lower(),
        slug(tarefa.get("complexity")) or "desconhecida",
    )
    task_slug = slug(tarefa.get("id", "task"))
    repeticao = registro["repetition"] or 1
    base = Path(diretorio) / provedor / slug(registro["strategy"]) / complexidade
    base.mkdir(parents=True, exist_ok=True)

    nome_base = f"{task_slug}-{complexidade}-run-{repeticao:02d}"
    nome = f"{nome_base}-{registro['experiment_id']}"
    pasta = base / nome
    pasta.mkdir(exist_ok=True)

    texto_path = None
    artefatos_criados = []
    try:
        if gerado is not None:
            texto_path = pasta / f"{nome}.txt"
            with texto_path.open("x", encoding="utf-8", newline="") as arq:
                arq.write(gerado)
            artefatos_criados.append(texto_path)

        metadados = {c: v for c, v in registro.items() if c != "generated_tests"}
        metadados.update({
            "provider": provedor,
            "complexity": complexidade,
            "repetition": repeticao,
            "generated_tests_file": texto_path.name if texto_path else None,
        })
        meta_path = pasta / f"{nome}.metadata.json"
        with meta_path.open("x", encoding="utf-8", newline="") as arq:
            json.dump(metadados, arq, ensure_ascii=False, allow_nan=False, indent=2)
        artefatos_criados.append(meta_path)
    except OSError:
        for artefato in artefatos_criados:
            try:
                artefato.unlink()
            except OSError:
                pass
        try:
            pasta.rmdir()
        except OSError:
            pass
        raise
    return pasta
