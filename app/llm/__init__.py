"""Adaptadores de cliente LLM com interface comum.

Cada adaptador converte a resposta do provedor para o formato comum:
  { "generated_tests": str, "input_tokens": int, "output_tokens": int }

As chaves de API nunca são logadas, persistidas ou incluídas em exceções.
"""

from __future__ import annotations

import re
from typing import Any

from app.context.document_loader import carregar_contexto_javal


def _montar_prompt(
    task: dict[str, Any],
    previous_tests: str | None,
    execution_feedback: dict | None,
) -> str:
    """Monta prompt de geração de testes de API a partir de uma tarefa.

    A documentação do JAVAL entra em toda chamada, igual para single-shot e
    agentic; testes anteriores e feedback só existem nas iterações do agentic.
    """
    partes = [
        "Você é um especialista em testes automatizados de API REST e está "
        "testando o sistema JAVAL.",
        "Use a documentação abaixo para entender as funcionalidades, as APIs "
        "e as regras de negócio do JAVAL.",
        "Não invente regras, endpoints ou comportamentos que não estejam "
        "na documentação.",
        "",
        "================ DOCUMENTAÇÃO DO JAVAL ================",
        carregar_contexto_javal(),
        "",
        "================ TAREFA ================",
        f"Tarefa: {task.get('title', '')}",
        f"Descrição: {task.get('description', '')}",
    ]
    requisitos = task.get("requirements")
    if requisitos:
        partes.append("Requisitos:")
        for req in requisitos:
            partes.append(f"  - {req}")
    comportamento = task.get("expected_behavior")
    if comportamento:
        partes.append(f"Comportamento esperado: {comportamento}")

    if previous_tests:
        partes.append(
            f"\nTestes gerados anteriormente:\n```python\n{previous_tests}\n```"
        )
    if execution_feedback:
        partes.append(f"\nResultado da execução dos testes: {execution_feedback}")
        partes.append(
            "Corrija os problemas apontados e retorne a versão corrigida dos testes."
        )
    else:
        partes.append("\nGere testes de API em Python usando pytest e requests.")
    partes.append("Retorne apenas o código Python, sem blocos de markdown.")

    return "\n".join(partes)


def _remover_markdown(texto: str) -> str:
    """Remove delimitadores de bloco de código Markdown do texto retornado pela LLM.

    Padrão esperado: ```python ... ``` ou ``` ... ```.
    Remove somente o bloco mais externo; não altera o conteúdo interno.
    """
    if not texto:
        return texto
    # Remove bloco de código com ou sem linguagem (python, py, etc.)
    padrao = re.compile(r"^\s*```[a-zA-Z]*\n?(.*?)\n?\s*```\s*$", re.DOTALL)
    correspondencia = padrao.match(texto.strip())
    if correspondencia:
        return correspondencia.group(1)
    return texto


class AnthropicClient:
    """Adaptador para a API da Anthropic (claude-*).

    Configurado para esforço medium, conforme aprovado pelo orientador do TCC.
    Claude Sonnet 5.5 usa raciocínio adaptativo por padrão; os blocos de
    raciocínio (thinking) são filtrados — apenas o texto do código é retornado.
    """

    def __init__(self, api_key: str, model: str, effort: str = "medium") -> None:
        try:
            import anthropic as _anthropic
        except ImportError as exc:
            raise ImportError(
                "Pacote 'anthropic' não instalado. Execute: pip install anthropic"
            ) from exc
        self._client = _anthropic.Anthropic(api_key=api_key)
        self._model = model
        self._effort = effort

    def generate(
        self,
        task: dict[str, Any],
        previous_tests: str | None = None,
        execution_feedback: dict | None = None,
    ) -> dict[str, Any]:
        prompt = _montar_prompt(task, previous_tests, execution_feedback)
        try:
            mensagem = self._client.messages.create(
                model=self._model,
                max_tokens=16000,
                output_config={"effort": self._effort},
                messages=[{"role": "user", "content": prompt}],
            )
        except Exception as exc:
            tipo = type(exc).__name__
            # Não inclui a exceção original para evitar vazar detalhes de autenticação.
            raise RuntimeError(
                f"Erro na chamada à API da Anthropic (modelo={self._model}): {tipo}"
            ) from exc

        # Extrai somente blocos de texto; ignora blocos thinking/redacted_thinking.
        texto = ""
        for bloco in mensagem.content:
            if getattr(bloco, "type", None) == "text":
                texto = bloco.text
                break

        # Tokens de entrada e saída (sem duplicar tokens de raciocínio).
        # A Anthropic contabiliza thinking tokens dentro de output_tokens; não há
        # campo separado para tokens de raciocínio no Sonnet 5.5 / Opus 5.5.
        tokens_entrada = mensagem.usage.input_tokens
        tokens_saida = mensagem.usage.output_tokens

        return {
            "generated_tests": _remover_markdown(texto),
            "input_tokens": tokens_entrada,
            "output_tokens": tokens_saida,
        }


class GeminiClient:
    """Adaptador para a API do Google Gemini.

    ATENÇÃO: o modelo "Gemini 3.8 Flash" aprovado pelo orientador não corresponde
    a nenhum ID oficial conhecido. Confirme o ID correto antes das execuções oficiais.
    O parâmetro `effort` é registrado nos metadados, mas a API Gemini não possui
    um parâmetro equivalente direto; o comportamento padrão do modelo é utilizado.
    """

    def __init__(self, api_key: str, model: str, effort: str = "medium") -> None:
        try:
            import google.generativeai as genai
        except ImportError as exc:
            raise ImportError(
                "Pacote 'google-generativeai' não instalado. "
                "Execute: pip install google-generativeai"
            ) from exc
        genai.configure(api_key=api_key)
        self._modelo = genai.GenerativeModel(model)
        self._model_name = model
        self._effort = effort

    def generate(
        self,
        task: dict[str, Any],
        previous_tests: str | None = None,
        execution_feedback: dict | None = None,
    ) -> dict[str, Any]:
        prompt = _montar_prompt(task, previous_tests, execution_feedback)
        try:
            resposta = self._modelo.generate_content(prompt)
        except Exception as exc:
            raise RuntimeError(
                f"Erro na chamada à API do Gemini (modelo={self._model_name}): {type(exc).__name__}"
            ) from exc

        texto = resposta.text if hasattr(resposta, "text") else ""
        uso = getattr(resposta, "usage_metadata", None)
        return {
            "generated_tests": _remover_markdown(texto),
            "input_tokens": int(getattr(uso, "prompt_token_count", 0) or 0),
            "output_tokens": int(getattr(uso, "candidates_token_count", 0) or 0),
        }


def criar_cliente(
    provedor: str, api_key: str, model: str, effort: str = "medium"
) -> AnthropicClient | GeminiClient:
    """Instancia o cliente LLM para o provedor indicado."""
    if provedor == "anthropic":
        return AnthropicClient(api_key=api_key, model=model, effort=effort)
    if provedor == "gemini":
        return GeminiClient(api_key=api_key, model=model, effort=effort)
    raise ValueError(
        f"Provedor desconhecido: {provedor!r}. Use 'anthropic' ou 'gemini'."
    )
