"""Verifica chamadas reais para Claude Sonnet 5.5 e Gemini 3.8 Flash.

Pré-requisito: .env com ANTHROPIC_API_KEY e GEMINI_API_KEY preenchidas.

Uso:
    .venv\\Scripts\\python.exe scripts\\verificar_apis.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from app.config import MODELOS, ESFORCO, PRECOS

PROMPT_MINIMO = "Responda apenas com a palavra: OK"
TAREFA_MINIMA = {
    "id": "VERIFICACAO",
    "title": "Verificação de API",
    "description": "Teste mínimo de conectividade.",
    "requirements": [],
    "expected_behavior": "OK",
}

falhas = []


def verificar_anthropic():
    chave = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    model = MODELOS["anthropic"]
    if not chave:
        print(f"[ANTHROPIC] ANTHROPIC_API_KEY ausente — chamada ignorada.")
        return

    print(f"\n[ANTHROPIC] Testando {model} com esforço={ESFORCO}...")
    try:
        from app.llm import AnthropicClient
        client = AnthropicClient(api_key=chave, model=model, effort=ESFORCO)
        resultado = client.generate(TAREFA_MINIMA)
        preco = PRECOS[model]
        custo = (
            resultado["input_tokens"] * preco["entrada_por_token"]
            + resultado["output_tokens"] * preco["saida_por_token"]
        )
        print(f"  Texto    : {resultado['generated_tests']!r}")
        print(f"  Input    : {resultado['input_tokens']} tokens")
        print(f"  Output   : {resultado['output_tokens']} tokens")
        print(f"  Custo est: ${custo:.6f} USD")
        print(f"  [OK] Anthropic funcionando.")
    except Exception as exc:
        print(f"  [ERRO] {type(exc).__name__}: {exc}")
        falhas.append("anthropic")


def verificar_gemini():
    chave = os.environ.get("GEMINI_API_KEY", "").strip()
    model = MODELOS["gemini"]
    if not chave:
        print(f"\n[GEMINI] GEMINI_API_KEY ausente — chamada ignorada.")
        return

    print(f"\n[GEMINI] Testando {model} com thinking_level={ESFORCO}...")
    try:
        from app.llm import GeminiClient
        client = GeminiClient(api_key=chave, model=model, effort=ESFORCO)
        resultado = client.generate(TAREFA_MINIMA)
        preco = PRECOS[model]
        custo = (
            resultado["input_tokens"] * preco["entrada_por_token"]
            + resultado["output_tokens"] * preco["saida_por_token"]
        )
        print(f"  Texto    : {resultado['generated_tests']!r}")
        print(f"  Input    : {resultado['input_tokens']} tokens")
        print(f"  Output   : {resultado['output_tokens']} tokens (inclui thinking)")
        print(f"  Custo est: ${custo:.6f} USD")
        print(f"  [OK] Gemini funcionando.")
    except Exception as exc:
        print(f"  [ERRO] {type(exc).__name__}: {exc}")
        falhas.append("gemini")


if __name__ == "__main__":
    print("=== Verificação de APIs — TCC ===")
    print(f"Modelos : {MODELOS}")
    print(f"Esforço : {ESFORCO}")

    verificar_anthropic()
    verificar_gemini()

    print("\n=== Resultado ===")
    if not falhas:
        print("Todas as APIs disponíveis responderam com sucesso.")
    else:
        print(f"Falhas: {falhas}")
        sys.exit(1)
