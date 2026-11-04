"""Script de piloto real — executa exatamente 1 experimento controlado.

Parâmetros fixos:
  modelo    : claude-sonnet-5-5
  estratégia: single-shot
  tarefa    : TASK-001 (Cadastro Inicial de Máquina)
  repetição : 1
  is_pilot  : True

Uso:
    python pilot_run.py

Variáveis de ambiente necessárias (via .env):
    ANTHROPIC_API_KEY
    JAVAL_EMAIL     (obrigatório — sem valor padrão)
    JAVAL_PASSWORD  (obrigatório — sem valor padrão)
    JAVAL_BASE_URL  (padrão: http://localhost:8080)
"""

import json
import os
import sys
from decimal import Decimal
from pathlib import Path

# Carrega .env manualmente (sem depender de python-dotenv)
_env_path = Path(__file__).parent / ".env"
if _env_path.exists():
    for line in _env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip())

from app.config import MODELOS, ESFORCO, estimar_custo_lote, PRECOS
from app.experiment.runner import executar_experimento
from app.llm import AnthropicClient
from app.tasks.task_loader import load_tasks as carregar_tarefas

JAVAL_BASE_URL = os.environ.get("JAVAL_BASE_URL", "http://localhost:8080")
JAVAL_EMAIL    = os.environ.get("JAVAL_EMAIL", "")
JAVAL_PASSWORD = os.environ.get("JAVAL_PASSWORD", "")

def _verificar_credenciais() -> None:
    ausentes = [v for v in ("JAVAL_EMAIL", "JAVAL_PASSWORD") if not os.environ.get(v)]
    if ausentes:
        print(
            "ERRO: variável(is) de ambiente obrigatória(s) não configurada(s): "
            + ", ".join(ausentes)
            + "\nDefina-as no arquivo .env ou no ambiente antes de executar."
        )
        sys.exit(1)

PASTA_PILOTO = "results/piloto"


def _obter_token_javal() -> str:
    import requests as req
    resp = req.post(
        f"{JAVAL_BASE_URL}/api/companies/login",
        json={"email": JAVAL_EMAIL, "password": JAVAL_PASSWORD},
        timeout=10,
    )
    resp.raise_for_status()
    token = resp.json()["token"]
    return token


def _fazer_executor_com_token(token: str):
    """Retorna executor que injeta token via variável de ambiente."""
    import subprocess, sys, tempfile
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
                    [sys.executable, "-m", "pytest", str(arquivo),
                     "-v", "--tb=short", "--no-header"],
                    capture_output=True, text=True, timeout=60,
                    cwd=tmpdir, env=env,
                )
            except subprocess.TimeoutExpired:
                return {"success": False, "output": "", "error": "Timeout (60s)."}
            except Exception as exc:
                return {"success": False, "output": "", "error": str(exc)}
        saida = (proc.stdout or "") + (proc.stderr or "")
        return {
            "success": proc.returncode == 0,
            "output": saida,
            "error": None if proc.returncode == 0 else saida,
        }
    return execute


def main():
    _verificar_credenciais()
    modelo = MODELOS["anthropic"]   # claude-sonnet-5-5
    preco  = PRECOS[modelo]

    # Estimativa de custo (27k tokens docs + 700 prompt, 3k saída)
    tokens_entrada_est = 28_000
    tokens_saida_est   = 3_000
    custo_est = (
        Decimal(tokens_entrada_est) * preco["entrada_por_token"]
        + Decimal(tokens_saida_est) * preco["saida_por_token"]
    )
    print(f"\n=== PILOTO TCC — 1 experimento real ===")
    print(f"  Modelo     : {modelo}")
    print(f"  Estratégia : single-shot")
    print(f"  Tarefa     : TASK-001 — Cadastro Inicial de Máquina")
    print(f"  Repetição  : 1  |  is_pilot=True")
    print(f"  Custo est. : ~${float(custo_est):.4f} USD")
    print(f"  JAVAL      : {JAVAL_BASE_URL}")
    print()

    # Verificar JAVAL
    print("1. Verificando JAVAL...", end=" ", flush=True)
    try:
        import requests as req
        r = req.post(
            f"{JAVAL_BASE_URL}/api/companies/login",
            json={"email": "nao@existe.com", "password": "x"},
            timeout=5,
        )
        print(f"OK (HTTP {r.status_code})")
    except Exception as e:
        print(f"FALHOU — {e}")
        sys.exit(1)

    # Obter token
    print("2. Obtendo token JWT...", end=" ", flush=True)
    try:
        token = _obter_token_javal()
        print("OK")
    except Exception as e:
        print(f"FALHOU — {e}")
        sys.exit(1)

    # Carregar tarefa
    print("3. Carregando TASK-001...", end=" ", flush=True)
    tarefas = carregar_tarefas()
    task = next((t for t in tarefas if t["id"] == "TASK-001"), None)
    if not task:
        print("TASK-001 não encontrada em tasks.json")
        sys.exit(1)
    print(f"OK — '{task['title']}'")

    # Criar cliente LLM
    print("4. Criando cliente Anthropic...", end=" ", flush=True)
    from app.config import obter_chave_api
    api_key = obter_chave_api("anthropic")
    client = AnthropicClient(api_key=api_key, model=modelo, effort=ESFORCO)
    print("OK")

    # Executor com token injetado
    executor = _fazer_executor_com_token(token)

    print(f"\n--- Iniciando experimento real ---\n")

    resultado = executar_experimento(
        task=task,
        client=client,
        model=modelo,
        strategy_name="single-shot",
        diretorio_resultados=PASTA_PILOTO,
        execute_tests=executor,
        complexity=task.get("complexity", "low"),
        effort=ESFORCO,
        repetition=1,
        is_pilot=True,
        limite_orcamento=Decimal("1.00"),
    )

    # Relatório
    print("\n=== RESULTADO DO PILOTO ===")
    print(f"  experiment_id  : {resultado['experiment_id']}")
    print(f"  task_id        : {resultado['task_id']}")
    print(f"  status         : {resultado['status']}")
    print(f"  duração        : {resultado['duration_seconds']:.1f}s")
    print(f"  tokens entrada : {resultado['input_tokens']}")
    print(f"  tokens saída   : {resultado['output_tokens']}")
    print(f"  custo estimado : ${resultado['estimated_cost']} USD")
    print(f"  stop_reason    : {resultado.get('stop_reason')}")

    exec_res = resultado.get("execution_result") or {}
    print(f"\n  execução pytest:")
    print(f"    success : {exec_res.get('success')}")
    if exec_res.get("output"):
        print(f"\n--- saída pytest ---")
        print(exec_res["output"][:3000])
        if len(exec_res.get("output","")) > 3000:
            print("... [truncado]")
        print("--- fim pytest ---")

    tests = resultado.get("generated_tests") or ""
    print(f"\n--- código gerado ({len(tests.splitlines())} linhas) ---")
    print(tests[:4000])
    if len(tests) > 4000:
        print("... [truncado — código completo nos arquivos JSON]")
    print("--- fim código ---")

    print(f"\n  Arquivos salvos em: {PASTA_PILOTO}/")
    arquivos = list(Path(PASTA_PILOTO).glob("*.*"))
    for a in arquivos:
        print(f"    {a.name}")


if __name__ == "__main__":
    main()
