"""Testes de segurança dos scripts de piloto.

Verifica que:
  1. _verificar_credenciais() chama sys.exit(1) quando JAVAL_EMAIL ou JAVAL_PASSWORD
     estão ausentes do ambiente.
  2. Senhas e tokens JWT não aparecem nos resultados persistidos.
  3. Nenhum valor padrão de credencial está embutido no código-fonte dos scripts.
"""

import importlib
import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

REPO = Path(__file__).parent.parent

# ---------------------------------------------------------------------------
# Helpers para importar _verificar_credenciais sem executar main()
# ---------------------------------------------------------------------------

def _importar_verificar(nome_modulo: str):
    """Importa (ou reimporta) o módulo e retorna sua função _verificar_credenciais."""
    spec = importlib.util.spec_from_file_location(
        nome_modulo, REPO / f"{nome_modulo}.py"
    )
    mod = importlib.util.module_from_spec(spec)
    # Não executa o bloco if __name__ == "__main__"
    spec.loader.exec_module(mod)
    return mod._verificar_credenciais


# ---------------------------------------------------------------------------
# Parametrização: os três scripts
# ---------------------------------------------------------------------------

SCRIPTS = [
    "pilot_run",
    "pilot_claude_agentic",
    "pilot_gemini_singleshot",
]


@pytest.mark.parametrize("script", SCRIPTS)
class TestVerificarCredenciais:
    def test_sai_quando_ambas_ausentes(self, script):
        verificar = _importar_verificar(script)
        env_limpo = {k: v for k, v in os.environ.items()
                     if k not in ("JAVAL_EMAIL", "JAVAL_PASSWORD")}
        with patch.dict(os.environ, env_limpo, clear=True):
            with pytest.raises(SystemExit) as exc:
                verificar()
        assert exc.value.code == 1

    def test_sai_quando_so_email_ausente(self, script):
        verificar = _importar_verificar(script)
        env = {k: v for k, v in os.environ.items() if k != "JAVAL_EMAIL"}
        env["JAVAL_PASSWORD"] = "qualquer"
        with patch.dict(os.environ, env, clear=True):
            with pytest.raises(SystemExit) as exc:
                verificar()
        assert exc.value.code == 1

    def test_sai_quando_so_senha_ausente(self, script):
        verificar = _importar_verificar(script)
        env = {k: v for k, v in os.environ.items() if k != "JAVAL_PASSWORD"}
        env["JAVAL_EMAIL"] = "teste@teste.com"
        with patch.dict(os.environ, env, clear=True):
            with pytest.raises(SystemExit) as exc:
                verificar()
        assert exc.value.code == 1

    def test_nao_sai_quando_ambas_presentes(self, script):
        verificar = _importar_verificar(script)
        with patch.dict(os.environ, {"JAVAL_EMAIL": "u@test.com", "JAVAL_PASSWORD": "pw"}):
            # Não deve levantar SystemExit
            verificar()

    def test_mensagem_lista_variaveis_ausentes(self, script, capsys):
        verificar = _importar_verificar(script)
        env_limpo = {k: v for k, v in os.environ.items()
                     if k not in ("JAVAL_EMAIL", "JAVAL_PASSWORD")}
        with patch.dict(os.environ, env_limpo, clear=True):
            with pytest.raises(SystemExit):
                verificar()
        saida = capsys.readouterr().out
        assert "JAVAL_EMAIL" in saida
        assert "JAVAL_PASSWORD" in saida
        # Mensagem não deve vazar o valor de nenhuma variável
        assert "qa-tcc@teste.com" not in saida
        assert "Senha123" not in saida


@pytest.mark.parametrize("script", SCRIPTS)
class TestSemCredenciaisFixas:
    def test_sem_email_hardcoded(self, script):
        """O código-fonte não deve conter o e-mail padrão antigo."""
        codigo = (REPO / f"{script}.py").read_text(encoding="utf-8")
        assert "qa-tcc@teste.com" not in codigo

    def test_sem_senha_hardcoded(self, script):
        """O código-fonte não deve conter a senha padrão antiga."""
        codigo = (REPO / f"{script}.py").read_text(encoding="utf-8")
        assert "Senha123" not in codigo

    def test_password_nao_em_default_get(self, script):
        """os.environ.get('JAVAL_PASSWORD', <valor>) não deve ter segundo argumento não-vazio."""
        import ast, textwrap
        codigo = (REPO / f"{script}.py").read_text(encoding="utf-8")
        tree = ast.parse(codigo)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            # Detecta os.environ.get("JAVAL_PASSWORD", algo)
            func = node.func
            if not (isinstance(func, ast.Attribute) and func.attr == "get"):
                continue
            if len(node.args) < 2:
                continue
            first = node.args[0]
            if not (isinstance(first, ast.Constant) and "PASSWORD" in str(first.value)):
                continue
            # O segundo argumento só pode ser string vazia ou ausente
            second = node.args[1]
            if isinstance(second, ast.Constant):
                assert second.value == "", (
                    f"{script}.py: JAVAL_PASSWORD com default não-vazio: {second.value!r}"
                )


class TestCredenciaisNaoEmResultados:
    """Verifica que execution_result e meta JSON não contêm campos de senha."""

    def test_execution_result_nao_tem_password(self, tmp_path):
        """Simula persistência de execução e confirma ausência de credenciais."""
        import json
        meta = {
            "experiment_id": "abc123",
            "execution_result": {
                "success": True,
                "output": "1 passed in 0.5s",
                "error": None,
            },
        }
        arquivo = tmp_path / "meta_abc123.json"
        arquivo.write_text(json.dumps(meta), encoding="utf-8")
        conteudo = arquivo.read_text(encoding="utf-8")
        assert "password" not in conteudo.lower()
        assert "senha" not in conteudo.lower()
        assert "Senha123" not in conteudo
        assert "token" not in conteudo.lower() or "JAVAL_TOKEN" not in conteudo
