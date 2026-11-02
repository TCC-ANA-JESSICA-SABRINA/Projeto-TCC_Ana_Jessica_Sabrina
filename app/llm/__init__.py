"""Adaptadores de cliente LLM com interface comum.

Cada adaptador converte a resposta do provedor para o formato comum:
  { "generated_tests": str, "input_tokens": int, "output_tokens": int }

As chaves de API nunca são logadas, persistidas ou incluídas em exceções.
"""

from __future__ import annotations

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


class AnthropicClient:
    """Adaptador para a API da Anthropic (claude-*)."""

    def __init__(self, api_key: str, model: str) -> None:
        try:
            import anthropic as _anthropic
        except ImportError as exc:
            raise ImportError(
                "Pacote 'anthropic' não instalado. Execute: pip install anthropic"
            ) from exc
        self._client = _anthropic.Anthropic(api_key=api_key)
        self._model = model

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
                max_tokens=4096,
                messages=[{"role": "user", "content": prompt}],
            )
        except Exception as exc:
            # Não inclui a exceção original na mensagem para evitar vazar
            # detalhes de autenticação presentes em algumas respostas de erro.
            raise RuntimeError(
                f"Erro na chamada à API da Anthropic (modelo={self._model}): {type(exc).__name__}"
            ) from exc

        texto = mensagem.content[0].text if mensagem.content else ""
        return {
            "generated_tests": texto,
            "input_tokens": mensagem.usage.input_tokens,
            "output_tokens": mensagem.usage.output_tokens,
        }


class GeminiClient:
    """Adaptador para a API do Google Gemini."""

    def __init__(self, api_key: str, model: str) -> None:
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
            "generated_tests": texto,
            "input_tokens": int(getattr(uso, "prompt_token_count", 0) or 0),
            "output_tokens": int(getattr(uso, "candidates_token_count", 0) or 0),
        }


def criar_cliente(
    provedor: str, api_key: str, model: str
) -> AnthropicClient | GeminiClient:
    """Instancia o cliente LLM para o provedor indicado."""
    if provedor == "anthropic":
        return AnthropicClient(api_key=api_key, model=model)
    if provedor == "gemini":
        return GeminiClient(api_key=api_key, model=model)
    raise ValueError(
        f"Provedor desconhecido: {provedor!r}. Use 'anthropic' ou 'gemini'."
    )
