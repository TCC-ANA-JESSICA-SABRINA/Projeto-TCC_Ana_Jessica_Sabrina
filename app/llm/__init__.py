"""Adaptadores de cliente LLM com interface comum.

Cada adaptador converte a resposta do provedor para o formato comum:
  { "generated_tests": str, "input_tokens": int, "output_tokens": int }

As chaves de API nunca são logadas, persistidas ou incluídas em exceções.
"""

from __future__ import annotations

import re
import time
from typing import Any

from app.config import API_MAX_RETRIES, GEMINI_TIMEOUT_MS, MAX_OUTPUT_TOKENS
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
        # max_retries=API_MAX_RETRIES evita retentativas automáticas descontroladas.
        self._client = _anthropic.Anthropic(api_key=api_key, max_retries=API_MAX_RETRIES)
        self._model = model
        self._effort = effort

    def ping(self) -> dict[str, Any]:
        """Verifica conectividade sem carregar documentação do JAVAL.

        Usa max_tokens=5 para minimizar custo. Retorna
        {"ok": bool, "latency_ms": int, "error": str | None}.
        """
        t0 = time.monotonic()
        try:
            self._client.messages.create(
                model=self._model,
                max_tokens=5,
                messages=[{"role": "user", "content": "OK"}],
            )
            return {"ok": True, "latency_ms": int((time.monotonic() - t0) * 1000), "error": None}
        except Exception as exc:
            return {"ok": False, "latency_ms": None, "error": type(exc).__name__}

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
                max_tokens=MAX_OUTPUT_TOKENS,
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
    """Adaptador para a API do Google Gemini via SDK google-genai.

    Usa thinking_level para controlar o raciocínio do gemini-3.8-flash.
    effort e thinking_level compartilham a mesma escala (low/medium/high).

    Tokens de raciocínio (thoughts_token_count) são somados aos tokens de saída
    pois a Google os fatura como saída. Os dois campos são separados no
    usage_metadata — não há dupla contagem.
    """

    def __init__(self, api_key: str, model: str, effort: str = "medium") -> None:
        try:
            from google import genai as _genai
            from google.genai import types as _types
        except ImportError as exc:
            raise ImportError(
                "Pacote 'google-genai' não instalado. "
                "Execute: pip install google-genai"
            ) from exc
        # HttpOptions.timeout é em MILISSEGUNDOS no SDK google-genai >= 1.0.
        # GEMINI_TIMEOUT_MS padrão = 300_000 ms (300 s).
        #
        # Política de retry: attempts=1 (via API_MAX_RETRIES) = UMA única chamada
        # por autorização, sem retentativas automáticas para nenhum código HTTP.
        # O mecanismo interno do SDK (tenacity) fica visível no traceback mesmo com
        # 1 tentativa — isso é estrutural, não indica que houve retry.
        # http_status_codes=[999] garante que nenhum código real aciona retentativa,
        # mesmo que a lógica de stop mude no futuro.
        self._client = _genai.Client(
            api_key=api_key,
            http_options=_types.HttpOptions(
                timeout=GEMINI_TIMEOUT_MS,
                retry_options=_types.HttpRetryOptions(
                    attempts=1,
                    http_status_codes=[999],
                ),
            ),
        )
        self._types = _types
        self._model_name = model
        self._effort = effort
        self._thinking_level = effort

    def ping(self) -> dict[str, Any]:
        """Verifica conectividade sem carregar documentação do JAVAL.

        Usa max_output_tokens=5 para minimizar custo. Retorna
        {"ok": bool, "latency_ms": int, "error": str | None}.
        """
        t0 = time.monotonic()
        try:
            config = self._types.GenerateContentConfig(
                thinking_config=self._types.ThinkingConfig(thinking_level=self._thinking_level),
                max_output_tokens=5,
            )
            self._client.models.generate_content(
                model=self._model_name,
                contents="OK",
                config=config,
            )
            return {"ok": True, "latency_ms": int((time.monotonic() - t0) * 1000), "error": None}
        except Exception as exc:
            return {"ok": False, "latency_ms": None, "error": type(exc).__name__}

    def generate(
        self,
        task: dict[str, Any],
        previous_tests: str | None = None,
        execution_feedback: dict | None = None,
    ) -> dict[str, Any]:
        prompt = _montar_prompt(task, previous_tests, execution_feedback)
        config = self._types.GenerateContentConfig(
            thinking_config=self._types.ThinkingConfig(thinking_level=self._thinking_level),
            max_output_tokens=MAX_OUTPUT_TOKENS,
        )
        try:
            resposta = self._client.models.generate_content(
                model=self._model_name,
                contents=prompt,
                config=config,
            )
        except Exception as exc:
            tipo = type(exc).__name__
            # Classifica o erro para facilitar tratamento pelo chamador.
            # ReadTimeout/ConnectTimeout → caller pode registrar custo desconhecido.
            # 429 → caller deve respeitar Retry-After e não tentar novamente.
            raise RuntimeError(
                f"Erro na chamada à API do Gemini (modelo={self._model_name}): {tipo}"
            ) from exc

        # .text filtra automaticamente blocos de raciocínio no google-genai SDK.
        texto = (resposta.text if hasattr(resposta, "text") else None) or ""
        uso = getattr(resposta, "usage_metadata", None)
        # Campos separados: candidates = saída visível, thoughts = raciocínio.
        tokens_saida = int(getattr(uso, "candidates_token_count", 0) or 0)
        tokens_raciocinio = int(getattr(uso, "thoughts_token_count", 0) or 0)
        return {
            "generated_tests": _remover_markdown(texto),
            "input_tokens": int(getattr(uso, "prompt_token_count", 0) or 0),
            "output_tokens": tokens_saida + tokens_raciocinio,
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
