"""Testes unitários dos clientes LLM — sem chamadas reais à API."""

import pytest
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
    def _make_client(self, texto="def test_g(): pass", in_tok=80, out_tok=25):
        uso = MagicMock()
        uso.prompt_token_count = in_tok
        uso.candidates_token_count = out_tok

        resposta = MagicMock()
        resposta.text = texto
        resposta.usage_metadata = uso

        genai = MagicMock()
        genai.GenerativeModel.return_value.generate_content.return_value = resposta

        google_mod = MagicMock()
        google_mod.generativeai = genai

        with patch.dict("sys.modules", {
            "google": google_mod,
            "google.generativeai": genai,
        }):
            from app.llm import GeminiClient
            client = GeminiClient.__new__(GeminiClient)
            client._model_name = "modelo-ficticio"
            client._modelo = genai.GenerativeModel.return_value
        return client

    def test_retorna_formato_comum(self):
        client = self._make_client()
        resultado = client.generate(TAREFA)
        assert resultado["generated_tests"] == "def test_g(): pass"
        assert resultado["input_tokens"] == 80
        assert resultado["output_tokens"] == 25

    def test_levanta_runtimeerror_em_falha_de_api(self):
        client = self._make_client()
        client._modelo.generate_content.side_effect = Exception("quota")

        with pytest.raises(RuntimeError, match="Gemini"):
            client.generate(TAREFA)

    def test_tokens_ausentes_viram_zero(self):
        uso = MagicMock()
        uso.prompt_token_count = None
        uso.candidates_token_count = None
        resposta = MagicMock()
        resposta.text = "code"
        resposta.usage_metadata = uso

        client = self._make_client()
        client._modelo.generate_content.return_value = resposta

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
        resposta = MagicMock()
        resposta.text = texto
        resposta.usage_metadata = uso

        genai = MagicMock()
        genai.GenerativeModel.return_value.generate_content.return_value = resposta

        google_mod = MagicMock()
        google_mod.generativeai = genai

        with patch.dict("sys.modules", {
            "google": google_mod,
            "google.generativeai": genai,
        }):
            from app.llm import GeminiClient
            client = GeminiClient.__new__(GeminiClient)
            client._model_name = "gemini-2.0-flash"
            client._effort = "medium"
            client._modelo = genai.GenerativeModel.return_value
        return client

    def test_remove_markdown_gemini(self):
        client = self._make_client_com_texto("```python\ndef test_g(): pass\n```")
        resultado = client.generate(TAREFA)
        assert resultado["generated_tests"] == "def test_g(): pass"
