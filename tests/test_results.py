"""Testes de persistência com dados fictícios, sem APIs."""

import csv
import json
import unittest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.evaluation.results import CAMPOS, salvar_resultado_json, salvar_resultados_csv


class TestResultados(unittest.TestCase):
    def setUp(self):
        self.temporario = TemporaryDirectory()
        self.addCleanup(self.temporario.cleanup)
        self.destino = Path(self.temporario.name) / "nova" / "pasta"
        self.registro = dict(zip(CAMPOS, (
            "exp-1", "tarefa-1", "modelo-ficticio", "agentic", 1.5,
            100, 20, 120, Decimal("0.000000000000000012300"),
            'def teste():\n    assert "ação, teste" == "ação, teste"',
        )))

    def ler_json(self, caminho):
        return json.loads(caminho.read_text(encoding="utf-8"))

    def ler_csv(self, caminho):
        with caminho.open(encoding="utf-8", newline="") as arquivo:
            reader = csv.DictReader(arquivo)
            self.assertEqual(reader.fieldnames, list(CAMPOS))
            registros = list(reader)
        for registro in registros:
            for campo, valor in registro.items():
                if valor == "":
                    registro[campo] = None
                elif campo in ("input_tokens", "output_tokens", "total_tokens"):
                    registro[campo] = int(valor)
                elif campo == "duration_seconds":
                    registro[campo] = float(valor)
        return registros

    def esperado(self):
        return {
            **dict.fromkeys(CAMPOS),
            **self.registro,
            "estimated_cost": str(self.registro["estimated_cost"]),
        }

    def test_json_completo(self):
        original = self.registro.copy()
        caminho = salvar_resultado_json(self.registro, self.destino)
        self.assertIsInstance(caminho, Path)
        self.assertEqual(self.ler_json(caminho), self.esperado())
        self.assertEqual(self.registro, original)

    def test_csv_completo_e_ausentes(self):
        caminho = salvar_resultados_csv(iter([self.registro, {}]), self.destino)
        self.assertEqual(self.ler_csv(caminho), [self.esperado(), dict.fromkeys(CAMPOS)])

    def test_zeros_e_texto_vazio(self):
        registro = {"experiment_id": "", "duration_seconds": 0,
                    "input_tokens": 0, "output_tokens": 0, "total_tokens": 0,
                    "estimated_cost": Decimal("0")}
        esperado = {**dict.fromkeys(CAMPOS), **registro,
                    "experiment_id": None, "estimated_cost": "0"}
        self.assertEqual(self.ler_json(salvar_resultado_json(registro, self.destino)), esperado)
        self.assertEqual(self.ler_csv(salvar_resultados_csv([registro], self.destino)), [esperado])

    def test_preserva_arquivos(self):
        for salvar, dados in ((salvar_resultado_json, self.registro),
                               (salvar_resultados_csv, [self.registro])):
            with self.subTest(funcao=salvar.__name__):
                primeiro = salvar(dados, self.destino)
                conteudo = primeiro.read_bytes()
                segundo = salvar(dados, self.destino)
                self.assertNotEqual(primeiro, segundo)
                self.assertTrue(segundo.exists())
                self.assertEqual(primeiro.read_bytes(), conteudo)

    def test_colisao_preserva_arquivo(self):
        self.destino.mkdir(parents=True)
        existente = self.destino / "resultado_repetido.json"
        existente.write_text("original", encoding="utf-8")
        with patch("app.evaluation.results.uuid4") as gerar:
            gerar.side_effect = [type("Id", (), {"hex": "repetido"})(),
                                type("Id", (), {"hex": "novo"})()]
            novo = salvar_resultado_json({}, self.destino)
        self.assertEqual(existente.read_text(encoding="utf-8"), "original")
        self.assertNotEqual(existente, novo)

    def test_csv_vazio(self):
        self.assertEqual(self.ler_csv(salvar_resultados_csv([], self.destino)), [])

    def test_dados_invalidos_antes_de_criar_pasta(self):
        casos = [({"api_key": "segredo-ficticio"}, ValueError),
                 ({"outro": 1}, ValueError), ({"model": 1}, TypeError),
                 ({"strategy": "outra"}, ValueError),
                 ({"input_tokens": True}, TypeError),
                 ({"total_tokens": -1}, ValueError),
                 ({"duration_seconds": float("nan")}, ValueError),
                 ({"duration_seconds": float("inf")}, ValueError),
                 ({"duration_seconds": -1}, ValueError),
                 ({"estimated_cost": 0.1}, TypeError),
                 ({"estimated_cost": "invalido"}, ValueError),
                 ({"estimated_cost": Decimal("NaN")}, ValueError),
                 ({"estimated_cost": "-1"}, ValueError), (None, TypeError)]
        for registro, erro in casos:
            for salvar, dados in ((salvar_resultado_json, registro),
                                   (salvar_resultados_csv, [self.registro, registro])):
                with self.subTest(registro=registro, funcao=salvar.__name__):
                    with self.assertRaises(erro):
                        salvar(dados, self.destino)
                    self.assertFalse(self.destino.exists())

    def test_falha_criacao_e_abertura(self):
        for alvo in ("pathlib.Path.mkdir", "pathlib.Path.open"):
            for salvar, dados in ((salvar_resultado_json, {}),
                                   (salvar_resultados_csv, [{}])):
                causa = PermissionError("falha simulada")
                with self.subTest(alvo=alvo, funcao=salvar.__name__):
                    with patch(alvo, side_effect=causa):
                        with self.assertRaises(OSError) as contexto:
                            salvar(dados, self.destino)
                    self.assertIs(contexto.exception.__cause__, causa)
                    self.assertIn(str(self.destino), str(contexto.exception))

    def test_falha_escrita_remove_parcial(self):
        def falhar(registro, arquivo, **opcoes):
            arquivo.write("parcial")
            raise OSError("falha simulada")

        with patch("app.evaluation.results.json.dump", side_effect=falhar):
            with self.assertRaises(OSError) as contexto:
                salvar_resultado_json(self.registro, self.destino)
        self.assertIsInstance(contexto.exception.__cause__, OSError)
        self.assertEqual(list(self.destino.iterdir()), [])

    def test_falha_csv_remove_parcial(self):
        with patch("app.evaluation.results.csv.DictWriter.writerows", side_effect=OSError("falha")):
            with self.assertRaises(OSError):
                salvar_resultados_csv([self.registro], self.destino)
        self.assertEqual(list(self.destino.iterdir()), [])

    def test_destino_padrao(self):
        with patch("app.evaluation.results._gravar", return_value=Path("ficticio")) as gravar:
            salvar_resultado_json({})
            self.assertEqual(gravar.call_args.args[0], "results")
            salvar_resultados_csv([])
            self.assertEqual(gravar.call_args.args[0], "results")


if __name__ == "__main__":
    unittest.main()
