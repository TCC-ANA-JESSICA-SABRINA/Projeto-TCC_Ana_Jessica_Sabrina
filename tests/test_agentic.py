
from app.strategies.agentic import AgenticStrategy


class FakeClient:
    def __init__(self):
        self.calls = []

    def generate(self, task, previous_tests, execution_feedback):
        self.calls.append({
            "task": task,
            "previous_tests": previous_tests,
            "execution_feedback": execution_feedback,
        })

        return {
            "generated_tests": f"# tentativa {len(self.calls)}",
            "input_tokens": 100,
            "output_tokens": 30,
        }


def test_agentic_repete_ate_os_testes_passarem():
    client = FakeClient()
    resultados_execucao = [
        {"success": False, "error": "Falha na primeira tentativa"},
        {"success": True},
    ]

    def execute_tests(testes):
        return resultados_execucao.pop(0)

    strategy = AgenticStrategy(max_iterations=3)

    resultado = strategy.generate(
        task={"id": "TASK-001"},
        client=client,
        execute_tests=execute_tests,
    )

    assert len(client.calls) == 2
    assert resultado["iterations"] == 2
    assert resultado["generated_tests"] == "# tentativa 2"
    assert client.calls[1]["previous_tests"] == "# tentativa 1"
    assert client.calls[1]["execution_feedback"] == {
        "success": False,
        "error": "Falha na primeira tentativa",
    }


def test_agentic_respeita_limite_de_iteracoes():
    client = FakeClient()

    def execute_tests(testes):
        return {"success": False, "error": "Ainda falhou"}

    strategy = AgenticStrategy(max_iterations=2)

    resultado = strategy.generate(
        task={"id": "TASK-001"},
        client=client,
        execute_tests=execute_tests,
    )

    assert len(client.calls) == 2
    assert resultado["iterations"] == 2
