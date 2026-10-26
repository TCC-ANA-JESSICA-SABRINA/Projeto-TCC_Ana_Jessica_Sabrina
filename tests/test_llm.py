"""Testes unitários dos clientes LLM — sem chamadas reais à API."""

import pytest
from unittest.mock import MagicMock, patch

from app.llm import _montar_prompt, criar_cliente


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
