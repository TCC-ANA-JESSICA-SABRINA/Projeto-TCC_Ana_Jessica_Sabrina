
from app.strategies.single_shot import SingleShotStrategy


class FakeClient:
    def __init__(self):
        self.calls = 0

    def generate(self, task):
        self.calls += 1
        return {
            "generated_tests": "def test_cadastro_maquina(): pass",
            "input_tokens": 100,
            "output_tokens": 30,
        }


def test_single_shot_faz_apenas_uma_chamada():
    client = FakeClient()
    strategy = SingleShotStrategy()

    resultado = strategy.generate(
        {"id": "TASK-001"},
        client,
    )

    assert client.calls == 1
    assert resultado["iterations"] == 1
    assert resultado["generated_tests"] == "def test_cadastro_maquina(): pass"
    assert len(resultado["calls"]) == 1
    assert resultado["calls"][0]["input_tokens"] == 100
    assert resultado["calls"][0]["output_tokens"] == 30
