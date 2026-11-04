"""Script de verificação da integração real com o Gemini 3.8 Flash.

Executa uma chamada mínima à API para confirmar:
  - SDK google-genai carrega corretamente
  - thinking_level="medium" é aceito sem erro
  - thoughts_token_count está presente no usage_metadata

Uso:
    python scripts/verificar_gemini_api.py
"""

import os
import sys

# Carrega .env se existir
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

api_key = os.environ.get("GEMINI_API_KEY", "").strip()
if not api_key:
    print("[ERRO] GEMINI_API_KEY não configurada. Crie um .env com a chave.")
    sys.exit(1)

try:
    from google import genai
    from google.genai import types
except ImportError:
    print("[ERRO] Pacote google-genai não instalado. Execute: pip install google-genai")
    sys.exit(1)

print("SDK google-genai carregado. Fazendo chamada real...")

client = genai.Client(api_key=api_key)
config = types.GenerateContentConfig(
    thinking_config=types.ThinkingConfig(thinking_level="medium")
)

try:
    resposta = client.models.generate_content(
        model="gemini-3.8-flash",
        contents="Responda apenas: OK",
        config=config,
    )
except Exception as exc:
    print(f"[ERRO] Chamada falhou: {type(exc).__name__}: {exc}")
    sys.exit(1)

uso = resposta.usage_metadata
print(f"[OK] Chamada bem-sucedida.")
print(f"     Texto: {resposta.text!r}")
print(f"     input_tokens        : {uso.prompt_token_count}")
print(f"     candidates_tokens   : {uso.candidates_token_count}")
print(f"     thoughts_tokens     : {uso.thoughts_token_count}")
print(f"     total_tokens        : {uso.total_token_count}")
print(f"     output_tokens (TCC) : {(uso.candidates_token_count or 0) + (uso.thoughts_token_count or 0)}")
