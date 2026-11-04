"""Testes unitários dos clientes LLM — sem chamadas reais à API."""

import pytest
from decimal import Decimal
from unittest.mock import MagicMock, patch

from app.llm import _montar_prompt, _remover_markdown, criar_cliente


TAREFA = {
    "id": "TASK-001",
    "title": "Cadastro de Máquina",
    "description": "Valida o registro de uma nova máquina.",
    "requirements": ["Status inicial: ATIVA"],
    "expected_behavior": "Retorna ATIVA.",
}


# ---------------------------------------------------------------------------
# _montar_prompt
# ---------------------------------------------------------------------------

class TestMontarPrompt:
    def test_inclui_titulo_e_descricao(self):
        prompt = _montar_prompt(TAREFA, None, None)
        assert "Cadastro de Máquina" in prompt
        assert "Valida o registro" in prompt

    def test_inclui_testes_anteriores(self):
        prompt = _montar_prompt(TAREFA, "def test_old(): pass", None)
        assert "test_old" in prompt

    def test_inclui_feedback(self):
        feedback = {"success": False, "error": "AssertionError"}
        prompt = _montar_prompt(TAREFA, None, feedback)
        assert "AssertionError" in prompt

    def test_sem_feedback_orienta_geracao(self):
        prompt = _montar_prompt(TAREFA, None, None)
        assert "pytest" in prompt.lower() or "gere" in prompt.lower()


# ---------------------------------------------------------------------------
# AnthropicClient com SDK falso
# ---------------------------------------------------------------------------

class TestAnthropicClient:
    def _make_client(self, texto="def test_x(): pass", in_tok=120, out_tok=40):
        """Cria AnthropicClient com SDK completamente falso via patch de importação."""
        conteudo = MagicMock()
        conteudo.type = "text"
        conteudo.text = texto
        mensagem = MagicMock()
        mensagem.content = [conteudo]
        mensagem.usage.input_tokens = in_tok
        mensagem.usage.output_tokens = out_tok

        sdk = MagicMock()
        sdk.Anthropic.return_value.messages.create.return_value = mensagem

        with patch.dict("sys.modules", {"anthropic": sdk}):
            from app.llm import AnthropicClient
            client = AnthropicClient.__new__(AnthropicClient)
            client._model = "modelo-ficticio"
            client._effort = "medium"
            client._client = sdk.Anthropic.return_value
        return client

    def test_retorna_formato_comum(self):
        client = self._make_client()
        resultado = client.generate(TAREFA)
        assert resultado["generated_tests"] == "def test_x(): pass"
        assert resultado["input_tokens"] == 120
        assert resultado["output_tokens"] == 40

    def test_inclui_previous_tests_no_prompt(self):
        chamadas = []

        def capturar(**kwargs):
            chamadas.append(kwargs)
            msg = MagicMock()
            msg.content = [MagicMock(text="ok")]
            msg.usage.input_tokens = 50
            msg.usage.output_tokens = 20
            return msg

        client = self._make_client()
        client._client.messages.create.side_effect = capturar
        client.generate(TAREFA, previous_tests="def test_old(): pass")

        prompt = chamadas[0]["messages"][0]["content"]
        assert "test_old" in prompt

    def test_levanta_runtimeerror_em_falha_de_api(self):
        client = self._make_client()
        client._client.messages.create.side_effect = Exception("rate limit")

        from app.llm import AnthropicClient
        with pytest.raises(RuntimeError, match="Anthropic"):
            client.generate(TAREFA)

    def test_levanta_importerror_sem_sdk(self):
        with patch.dict("sys.modules", {"anthropic": None}):  # type: ignore
            with pytest.raises((ImportError, TypeError)):
                from app.llm import AnthropicClient
                AnthropicClient(api_key="k", model="m")


# ---------------------------------------------------------------------------
# GeminiClient com SDK falso
# ---------------------------------------------------------------------------

class TestGeminiClient:
    def _make_client(self, texto="def test_g(): pass", in_tok=80, out_tok=25, think_tok=0):
        uso = MagicMock()
        uso.prompt_token_count = in_tok
        uso.candidates_token_count = out_tok
        uso.thoughts_token_count = think_tok

        resposta = MagicMock()
        resposta.text = texto
        resposta.usage_metadata = uso

        mock_api_client = MagicMock()
        mock_api_client.models.generate_content.return_value = resposta

        mock_types = MagicMock()

        from app.llm import GeminiClient
        client = GeminiClient.__new__(GeminiClient)
        client._model_name = "gemini-3.8-flash"
        client._thinking_level = "medium"
        client._client = mock_api_client
        client._types = mock_types
        return client

    def test_retorna_formato_comum(self):
        client = self._make_client()
        resultado = client.generate(TAREFA)
        assert resultado["generated_tests"] == "def test_g(): pass"
        assert resultado["input_tokens"] == 80
        assert resultado["output_tokens"] == 25

    def test_soma_thinking_tokens_no_output(self):
        client = self._make_client(out_tok=25, think_tok=100)
        resultado = client.generate(TAREFA)
        assert resultado["output_tokens"] == 125

    def test_repassa_thinking_level_medium(self):
        from app.config import MAX_OUTPUT_TOKENS
        client = self._make_client()
        client.generate(TAREFA)

        client._types.ThinkingConfig.assert_called_once_with(thinking_level="medium")
        client._types.GenerateContentConfig.assert_called_once_with(
            thinking_config=client._types.ThinkingConfig.return_value,
            max_output_tokens=MAX_OUTPUT_TOKENS,
        )

    def test_levanta_runtimeerror_em_falha_de_api(self):
        client = self._make_client()
        client._client.models.generate_content.side_effect = Exception("quota")

        with pytest.raises(RuntimeError, match="Gemini"):
            client.generate(TAREFA)

    def test_tokens_ausentes_viram_zero(self):
        uso = MagicMock()
        uso.prompt_token_count = None
        uso.candidates_token_count = None
        uso.thoughts_token_count = None
        resposta = MagicMock()
        resposta.text = "code"
        resposta.usage_metadata = uso

        client = self._make_client()
        client._client.models.generate_content.return_value = resposta

        resultado = client.generate(TAREFA)
        assert resultado["input_tokens"] == 0
        assert resultado["output_tokens"] == 0


# ---------------------------------------------------------------------------
# criar_cliente
# ---------------------------------------------------------------------------

def test_criar_cliente_provedor_invalido():
    with pytest.raises(ValueError, match="desconhecido"):
        criar_cliente("openai", "k", "m")


# ---------------------------------------------------------------------------
# GeminiClient — simulação de timeout e 429
# ---------------------------------------------------------------------------

class TestGeminiClientErros:
    def _make_client(self):
        from app.llm import GeminiClient
        client = GeminiClient.__new__(GeminiClient)
        client._model_name = "gemini-3.8-flash"
        client._thinking_level = "medium"
        client._client = MagicMock()
        client._types = MagicMock()
        return client

    def test_read_timeout_vira_runtimeerror_com_nome_do_tipo(self):
        client = self._make_client()

        class ReadTimeout(Exception):
            pass

        client._client.models.generate_content.side_effect = ReadTimeout("timed out")
        with pytest.raises(RuntimeError) as exc_info:
            client.generate({"id": "T", "title": "t", "description": "d"})
        assert "ReadTimeout" in str(exc_info.value)
        assert "Gemini" in str(exc_info.value)

    def test_client_error_429_vira_runtimeerror(self):
        client = self._make_client()
        exc_429 = Exception("429 Too Many Requests")
        client._client.models.generate_content.side_effect = exc_429
        with pytest.raises(RuntimeError, match="Gemini"):
            client.generate({"id": "T", "title": "t", "description": "d"})


# ---------------------------------------------------------------------------
# _remover_markdown
# ---------------------------------------------------------------------------

class TestRemoverMarkdown:
    def test_remove_bloco_python(self):
        texto = "```python\ndef test_x(): pass\n```"
        assert _remover_markdown(texto) == "def test_x(): pass"

    def test_remove_bloco_sem_linguagem(self):
        texto = "```\ndef test_x(): pass\n```"
        assert _remover_markdown(texto) == "def test_x(): pass"

    def test_nao_altera_codigo_sem_markdown(self):
        texto = "def test_x(): pass"
        assert _remover_markdown(texto) == "def test_x(): pass"

    def test_string_vazia(self):
        assert _remover_markdown("") == ""

    def test_nao_altera_conteudo_interno(self):
        inner = "def test_x():\n    assert 1 == 1\n    # comentário"
        assert _remover_markdown(f"```python\n{inner}\n```") == inner


# ---------------------------------------------------------------------------
# AnthropicClient — esforço medium e blocos thinking
# ---------------------------------------------------------------------------

class TestAnthropicClientEsforco:
    def _make_client_com_thinking(self, texto_codigo="def test_x(): pass"):
        """Cria client com resposta simulando bloco thinking + bloco text."""
        bloco_thinking = MagicMock()
        bloco_thinking.type = "thinking"
        bloco_thinking.thinking = "Vou analisar os requisitos..."

        bloco_text = MagicMock()
        bloco_text.type = "text"
        bloco_text.text = texto_codigo

        mensagem = MagicMock()
        mensagem.content = [bloco_thinking, bloco_text]
        mensagem.usage.input_tokens = 100
        mensagem.usage.output_tokens = 500

        sdk = MagicMock()
        sdk.Anthropic.return_value.messages.create.return_value = mensagem

        with patch.dict("sys.modules", {"anthropic": sdk}):
            from app.llm import AnthropicClient
            client = AnthropicClient.__new__(AnthropicClient)
            client._model = "claude-sonnet-5-5"
            client._effort = "medium"
            client._client = sdk.Anthropic.return_value
        return client

    def test_extrai_texto_ignorando_thinking(self):
        client = self._make_client_com_thinking("def test_ok(): pass")
        resultado = client.generate(TAREFA)
        assert resultado["generated_tests"] == "def test_ok(): pass"

    def test_remove_markdown_do_texto(self):
        client = self._make_client_com_thinking("```python\ndef test_ok(): pass\n```")
        resultado = client.generate(TAREFA)
        assert resultado["generated_tests"] == "def test_ok(): pass"

    def test_repassa_output_config_effort(self):
        chamadas = []

        def capturar(**kwargs):
            chamadas.append(kwargs)
            msg = MagicMock()
            bloco = MagicMock()
            bloco.type = "text"
            bloco.text = "def test_x(): pass"
            msg.content = [bloco]
            msg.usage.input_tokens = 50
            msg.usage.output_tokens = 20
            return msg

        client = self._make_client_com_thinking()
        client._client.messages.create.side_effect = capturar
        client.generate(TAREFA)

        assert chamadas[0]["output_config"] == {"effort": "medium"}


# ---------------------------------------------------------------------------
# GeminiClient — remoção de markdown
# ---------------------------------------------------------------------------

class TestGeminiClientMarkdown:
    def _make_client_com_texto(self, texto):
        uso = MagicMock()
        uso.prompt_token_count = 80
        uso.candidates_token_count = 25
        uso.thoughts_token_count = 0
        resposta = MagicMock()
        resposta.text = texto
        resposta.usage_metadata = uso

        mock_api_client = MagicMock()
        mock_api_client.models.generate_content.return_value = resposta

        from app.llm import GeminiClient
        client = GeminiClient.__new__(GeminiClient)
        client._model_name = "gemini-3.8-flash"
        client._thinking_level = "medium"
        client._client = mock_api_client
        client._types = MagicMock()
        return client

    def test_remove_markdown_gemini(self):
        client = self._make_client_com_texto("```python\ndef test_g(): pass\n```")
        resultado = client.generate(TAREFA)
        assert resultado["generated_tests"] == "def test_g(): pass"


# ---------------------------------------------------------------------------
# AnthropicClient.ping()
# ---------------------------------------------------------------------------

class TestAnthropicClientPing:
    def _make_client(self):
        sdk = MagicMock()
        sdk.Anthropic.return_value.messages.create.return_value = MagicMock()

        from app.llm import AnthropicClient
        client = AnthropicClient.__new__(AnthropicClient)
        client._model = "claude-sonnet-5-5"
        client._effort = "medium"
        client._client = sdk.Anthropic.return_value
        return client

    def test_ping_ok_retorna_true(self):
        client = self._make_client()
        resultado = client.ping()
        assert resultado["ok"] is True
        assert resultado["error"] is None
        assert isinstance(resultado["latency_ms"], int)

    def test_ping_falha_retorna_false(self):
        client = self._make_client()
        client._client.messages.create.side_effect = Exception("connection error")
        resultado = client.ping()
        assert resultado["ok"] is False
        assert resultado["error"] == "Exception"
        assert resultado["latency_ms"] is None

    def test_ping_usa_max_tokens_5(self):
        chamadas = []

        def capturar(**kwargs):
            chamadas.append(kwargs)
            return MagicMock()

        client = self._make_client()
        client._client.messages.create.side_effect = capturar
        client.ping()

        assert chamadas[0]["max_tokens"] == 5
        assert chamadas[0]["messages"][0]["content"] == "OK"


# ---------------------------------------------------------------------------
# GeminiClient.ping()
# ---------------------------------------------------------------------------

class TestGeminiClientPing:
    def _make_client(self):
        mock_api_client = MagicMock()
        mock_api_client.models.generate_content.return_value = MagicMock()

        from app.llm import GeminiClient
        client = GeminiClient.__new__(GeminiClient)
        client._model_name = "gemini-3.8-flash"
        client._thinking_level = "medium"
        client._client = mock_api_client
        client._types = MagicMock()
        return client

    def test_ping_ok_retorna_true(self):
        client = self._make_client()
        resultado = client.ping()
        assert resultado["ok"] is True
        assert resultado["error"] is None
        assert isinstance(resultado["latency_ms"], int)

    def test_ping_falha_retorna_false(self):
        client = self._make_client()
        client._client.models.generate_content.side_effect = Exception("503")
        resultado = client.ping()
        assert resultado["ok"] is False
        assert resultado["error"] == "Exception"
        assert resultado["latency_ms"] is None

    def test_ping_usa_max_output_tokens_5(self):
        client = self._make_client()
        client.ping()
        client._types.GenerateContentConfig.assert_called_once_with(
            thinking_config=client._types.ThinkingConfig.return_value,
            max_output_tokens=5,
        )
        client._client.models.generate_content.assert_called_once_with(
            model="gemini-3.8-flash",
            contents="OK",
            config=client._types.GenerateContentConfig.return_value,
        )


# ---------------------------------------------------------------------------
# estimar_custo_lote
# ---------------------------------------------------------------------------

class TestEstimarCustoLote:
    def test_custo_single_shot_anthropic(self):
        from app.config import estimar_custo_lote
        custo = estimar_custo_lote(
            n_execucoes=1,
            tokens_entrada_por_chamada=10_000,
            tokens_saida_por_chamada=5_000,
            model="claude-sonnet-5-5",
        )
        # 10000 * 0.000002 + 5000 * 0.00001 = 0.02 + 0.05 = 0.07
        assert custo == Decimal("0.07")

    def test_custo_lote_gemini(self):
        from app.config import estimar_custo_lote
        custo = estimar_custo_lote(
            n_execucoes=36,
            tokens_entrada_por_chamada=10_000,
            tokens_saida_por_chamada=5_000,
            model="gemini-3.8-flash",
        )
        # por execucao: 10000*0.00000075 + 5000*0.00000375 = 0.0075 + 0.01875 = 0.02625
        # 36 execucoes = 36 * 0.02625 = 0.945
        assert custo == Decimal("0.945")

    def test_modelo_desconhecido_levanta_valueerror(self):
        from app.config import estimar_custo_lote
        with pytest.raises(ValueError, match="não tem preço"):
            estimar_custo_lote(1, 1000, 500, "modelo-inexistente")

    def test_n_iteracoes_multiplica_custo(self):
        from app.config import estimar_custo_lote
        custo_1 = estimar_custo_lote(1, 10_000, 5_000, "claude-sonnet-5-5", n_iteracoes=1.0)
        custo_3 = estimar_custo_lote(1, 10_000, 5_000, "claude-sonnet-5-5", n_iteracoes=3.0)
        assert custo_3 == custo_1 * 3


# ---------------------------------------------------------------------------
# GeminiClient — comportamento de retry (1 chamada por autorização)
# ---------------------------------------------------------------------------

class TestGeminiClientRetry:
    """Verifica que o GeminiClient realiza exatamente 1 chamada HTTP por generate().

    O SDK google-genai usa tenacity internamente, que aparece no traceback mesmo
    sem retentativas. Com HttpRetryOptions(attempts=1, http_status_codes=[999]),
    o stop_after_attempt(1) garante 1 única tentativa independente do erro.
    """

    def _make_client_com_sdk_falso(self):
        """Cria GeminiClient sem inicializar o SDK real."""
        from app.llm import GeminiClient
        client = GeminiClient.__new__(GeminiClient)
        client._model_name = "gemini-3.8-flash"
        client._thinking_level = "medium"
        client._types = MagicMock()
        return client

    def test_503_levanta_runtime_error_sem_retry(self):
        """503 do SDK deve levantar RuntimeError sem retentativa."""
        from google.genai.errors import ServerError

        client = self._make_client_com_sdk_falso()
        mock_sdk = MagicMock()

        # Simula 503 ServerError do SDK
        erro_503 = ServerError(503, {"error": {"code": 503, "message": "UNAVAILABLE", "status": "UNAVAILABLE"}}, MagicMock())
        mock_sdk.models.generate_content.side_effect = erro_503
        client._client = mock_sdk

        with pytest.raises(RuntimeError, match="ServerError"):
            client.generate(TAREFA)

        # Uma única chamada — sem retry
        assert mock_sdk.models.generate_content.call_count == 1

    def test_429_levanta_runtime_error_sem_retry(self):
        """429 do SDK deve levantar RuntimeError sem retentativa."""
        from google.genai.errors import ClientError

        client = self._make_client_com_sdk_falso()
        mock_sdk = MagicMock()

        erro_429 = ClientError(429, {"error": {"code": 429, "message": "RESOURCE_EXHAUSTED", "status": "RESOURCE_EXHAUSTED"}}, MagicMock())
        mock_sdk.models.generate_content.side_effect = erro_429
        client._client = mock_sdk

        with pytest.raises(RuntimeError, match="ClientError"):
            client.generate(TAREFA)

        assert mock_sdk.models.generate_content.call_count == 1

    def test_timeout_levanta_runtime_error_sem_retry(self):
        """ReadTimeout deve levantar RuntimeError sem retentativa."""
        import httpx

        client = self._make_client_com_sdk_falso()
        mock_sdk = MagicMock()

        mock_sdk.models.generate_content.side_effect = httpx.ReadTimeout("timeout")
        client._client = mock_sdk

        with pytest.raises(RuntimeError, match="ReadTimeout"):
            client.generate(TAREFA)

        assert mock_sdk.models.generate_content.call_count == 1

    def test_config_cliente_usa_attempts_1(self):
        """GeminiClient.__init__ deve configurar attempts=1 no HttpRetryOptions."""
        from app.llm import GeminiClient
        import inspect
        src = inspect.getsource(GeminiClient.__init__)
        assert "attempts=1" in src
        assert "http_status_codes=[999]" in src
