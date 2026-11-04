"""Piloto isolado — Gemini Single-shot, TASK-001, repetição 1, is_pilot=True.

Uso:
    python pilot_gemini_singleshot.py

Variáveis de ambiente necessárias (via .env):
    GEMINI_API_KEY
    JAVAL_EMAIL     (obrigatório — sem valor padrão)
    JAVAL_PASSWORD  (obrigatório — sem valor padrão)
    JAVAL_BASE_URL  (padrão: http://localhost:8080)
"""

import os
import sys
from decimal import Decimal
from pathlib import Path

_env_path = Path(__file__).parent / ".env"
if _env_path.exists():
    for line in _env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip())

from app.config import MODELOS, ESFORCO, PRECOS
from app.experiment.runner import executar_experimento
from app.llm import GeminiClient
from app.tasks.task_loader import load_tasks

JAVAL_BASE_URL = os.environ.get("JAVAL_BASE_URL", "http://localhost:8080")
JAVAL_EMAIL    = os.environ.get("JAVAL_EMAIL", "")
JAVAL_PASSWORD = os.environ.get("JAVAL_PASSWORD", "")
PASTA_PILOTO   = "results/piloto"

def _verificar_credenciais() -> None:
    ausentes = [v for v in ("JAVAL_EMAIL", "JAVAL_PASSWORD") if not os.environ.get(v)]
    if ausentes:
        print(
            "ERRO: variável(is) de ambiente obrigatória(s) não configurada(s): "
            + ", ".join(ausentes)
            + "\nDefina-as no arquivo .env ou no ambiente antes de executar."
        )
        sys.exit(1)
MODELO         = MODELOS["gemini"]   # gemini-3.8-flash


def _obter_token_javal() -> str:
    import requests as req
    resp = req.post(
        f"{JAVAL_BASE_URL}/api/companies/login",
        json={"email": JAVAL_EMAIL, "password": JAVAL_PASSWORD},
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json()["token"]


def _executor_com_token(token: str):
    import subprocess, sys as _sys, tempfile
    from pathlib import Path as _Path

    def execute(code: str) -> dict:
        if not code or not code.strip():
            return {"success": False, "output": "", "error": "Código vazio."}
        env = os.environ.copy()
        env["JAVAL_BASE_URL"] = JAVAL_BASE_URL
        env["JAVAL_TOKEN"]    = token
        with tempfile.TemporaryDirectory() as tmpdir:
            arquivo = _Path(tmpdir) / "test_gerado.py"
            arquivo.write_text(code, encoding="utf-8")
            try:
                proc = subprocess.run(
                    [_sys.executable, "-m", "pytest", str(arquivo),
                     "-v", "--tb=short", "--no-header"],
                    capture_output=True, text=True, timeout=60,
                    cwd=tmpdir, env=env,
                )
            except subprocess.TimeoutExpired:
                return {"success": False, "output": "", "error": "Timeout (60s)."}
            except Exception as exc:
                return {"success": False, "output": "", "error": str(exc)}
        saida = (proc.stdout or "") + (proc.stderr or "")
        return {"success": proc.returncode == 0, "output": saida,
                "error": None if proc.returncode == 0 else saida}
    return execute


def main():
    _verificar_credenciais()
    preco = PRECOS[MODELO]
    # Estimativa baseada nos 51.722 tokens reais do piloto Claude
    tokens_entrada_est = 55_000   # Gemini tokeniza de forma diferente; margem conservadora
    tokens_saida_est   = 4_000
    custo_est = (
        Decimal(tokens_entrada_est) * preco["entrada_por_token"]
        + Decimal(tokens_saida_est) * preco["saida_por_token"]
    )
    print(f"\n=== PILOTO Gemini Single-shot ===")
    print(f"  Modelo     : {MODELO}")
    print(f"  Estratégia : single-shot")
    print(f"  Tarefa     : TASK-001 — Cadastro Inicial de Máquina")
    print(f"  Repetição  : 1  |  is_pilot=True")
    print(f"  Custo est. : ~${float(custo_est):.4f} USD")
    print(f"  JAVAL      : {JAVAL_BASE_URL}\n")

    print("1. Verificando JAVAL...", end=" ", flush=True)
    try:
        import requests as req
        r = req.post(f"{JAVAL_BASE_URL}/api/companies/login",
                     json={"email": "nao@existe.com", "password": "x"}, timeout=5)
        print(f"OK (HTTP {r.status_code})")
    except Exception as e:
        print(f"FALHOU — {e}"); sys.exit(1)

    print("2. Obtendo token JWT...", end=" ", flush=True)
    try:
        token = _obter_token_javal(); print("OK")
    except Exception as e:
        print(f"FALHOU — {e}"); sys.exit(1)

    print("3. Carregando TASK-001...", end=" ", flush=True)
    tarefas = load_tasks()
    task = next((t for t in tarefas if t["id"] == "TASK-001"), None)
    if not task:
        print("TASK-001 não encontrada"); sys.exit(1)
    print(f"OK — '{task['title']}'")

    print("4. Criando cliente Gemini...", end=" ", flush=True)
    from app.config import obter_chave_api
    api_key = obter_chave_api("gemini")
    client = GeminiClient(api_key=api_key, model=MODELO, effort=ESFORCO)
    print("OK")

    executor = _executor_com_token(token)
    print(f"\n--- Iniciando experimento real ---\n")

    resultado = executar_experimento(
        task=task, client=client, model=MODELO,
        strategy_name="single-shot",
        diretorio_resultados=PASTA_PILOTO,
        execute_tests=executor,
        complexity=task.get("complexity", "low"),
        effort=ESFORCO, repetition=1, is_pilot=True,
        limite_orcamento=Decimal("1.00"),
    )

    print("\n=== RESULTADO ===")
    print(f"  experiment_id  : {resultado['experiment_id']}")
    print(f"  status         : {resultado['status']}")
    print(f"  duração        : {resultado['duration_seconds']:.1f}s")
    print(f"  tokens entrada : {resultado['input_tokens']}")
    print(f"  tokens saída   : {resultado['output_tokens']}")
    print(f"  custo real     : ${resultado['estimated_cost']} USD")
    print(f"  stop_reason    : {resultado.get('stop_reason')}")

    exec_res = resultado.get("execution_result") or {}
    print(f"\n  execução pytest: success={exec_res.get('success')}")
    if exec_res.get("output"):
        print(f"\n--- saída pytest ---\n{exec_res['output'][:3000]}\n--- fim ---")

    tests = resultado.get("generated_tests") or ""
    print(f"\n--- código gerado ({len(tests.splitlines())} linhas) ---")
    print(tests[:4000])
    if len(tests) > 4000:
        print("... [truncado — completo nos JSONs]")
    print(f"\n  Arquivos em: {PASTA_PILOTO}/")


if __name__ == "__main__":
    main()
