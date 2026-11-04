"""Executor de testes gerados por LLM via subprocesso isolado.

AVISO DE SEGURANÇA
------------------
Este módulo executa código Python gerado por um modelo de linguagem em um
subprocesso separado. Isso reduz o risco de afetar o processo principal, mas
NÃO constitui um sandbox completo: o subprocesso herda as variáveis de ambiente
do processo pai e tem acesso ao sistema de arquivos e à rede do host.

Para ambientes de produção ou execução de código não confiável, use isolamento
adicional (por exemplo, um container Docker sem acesso de rede). O executor
foi projetado para ser substituível: qualquer callable que aceite `str` e
retorne `{"success": bool, "output": str, "error": str | None}` pode ser
usado no lugar de `Executor.execute`.
"""

import subprocess
import sys
import tempfile
from pathlib import Path


class Executor:
    """Executa código de testes Python em subprocesso com timeout configurável."""

    def __init__(self, timeout: int = 30) -> None:  # noqa: D107
        if isinstance(timeout, bool) or not isinstance(timeout, int) or timeout < 1:
            raise ValueError("timeout deve ser um inteiro positivo (segundos).")
        self.timeout = timeout

    def execute(self, code: str) -> dict:
        """
        Executa `code` como arquivo pytest em subprocesso isolado.

        Retorna:
            {
                "success": bool,
                "output": str,   # stdout + stderr combinados
                "error": str | None,  # None em caso de sucesso
            }
        """
        if not isinstance(code, str):
            raise TypeError("O código de teste deve ser uma string Python.")
        if not code.strip():
            return {"success": False, "output": "", "error": "Código de teste vazio."}

        with tempfile.TemporaryDirectory() as tmpdir:
            arquivo = Path(tmpdir) / "test_gerado.py"
            arquivo.write_text(code, encoding="utf-8")

            try:
                proc = subprocess.run(
                    [sys.executable, "-m", "pytest", str(arquivo), "-q", "--tb=short",
                     "--no-header"],
                    capture_output=True,
                    text=True,
                    timeout=self.timeout,
                    cwd=tmpdir,
                )
            except subprocess.TimeoutExpired:
                return {
                    "success": False,
                    "output": "",
                    "error": f"Timeout: a execução ultrapassou {self.timeout}s.",
                }
            except Exception as exc:
                return {
                    "success": False,
                    "output": "",
                    "error": f"Falha ao iniciar subprocesso: {exc}",
                }

        saida = (proc.stdout or "") + (proc.stderr or "")
        sucesso = proc.returncode == 0
        return {
            "success": sucesso,
            "output": saida,
            "error": None if sucesso else saida,
        }
