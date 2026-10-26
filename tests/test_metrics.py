"""Testes locais com dados e preços fictícios, sem acesso a APIs."""

import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.evaluation.metrics import (
    calcular_custo, calcular_duracao, calcular_total_tokens,
    somar_tokens_entrada, somar_tokens_saida,
)


class TestTokens(unittest.TestCase):
    def test_todas_as_iteracoes(self):
        chamadas = [
            {"tokens_entrada": 100, "tokens_saida": 50},
            {"tokens_entrada": 200, "tokens_saida": 80},
            {"tokens_entrada": 150, "tokens_saida": 70},
        ]
        entrada = somar_tokens_entrada(chamadas)
        saida = somar_tokens_saida(chamadas)
        self.assertEqual(entrada, 450)
        self.assertEqual(saida, 200)
        self.assertEqual(calcular_total_tokens(entrada, saida), 650)

    def test_vazio_e_chamada_unica(self):
        for funcao, campo in ((somar_tokens_entrada, "tokens_entrada"),
                              (somar_tokens_saida, "tokens_saida")):
            self.assertEqual(funcao([]), 0)
            self.assertEqual(funcao([{campo: 17}]), 17)
            self.assertEqual(funcao(iter([{campo: 0}, {campo: 17}])), 17)
        self.assertEqual(calcular_total_tokens(0, 0), 0)

    def test_tokens_invalidos(self):
        for valor, erro in ((-1, ValueError), (None, TypeError),
                            (1.5, TypeError), (True, TypeError), ("3", TypeError)):
            for funcao, campo in ((somar_tokens_entrada, "tokens_entrada"),
                                  (somar_tokens_saida, "tokens_saida")):
                with self.subTest(funcao=funcao.__name__, valor=valor):
                    with self.assertRaises(erro):
                        funcao([{campo: valor}])
            for entrada, saida in ((valor, 0), (0, valor)):
                with self.assertRaises(erro):
                    calcular_total_tokens(entrada, saida)

    def test_registros_invalidos(self):
        for funcao in (somar_tokens_entrada, somar_tokens_saida):
            with self.assertRaises(ValueError):
                funcao([{}])
            with self.assertRaises(TypeError):
                funcao([None])
            with self.assertRaises(TypeError):
                funcao(None)


class TestDuracao(unittest.TestCase):
    def test_duracao_direta(self):
        for valor in (0, 2.5, Decimal("2.5")):
            resultado = calcular_duracao(duracao=valor)
            self.assertEqual(resultado, float(valor))
            self.assertIsInstance(resultado, float)

    def test_horarios_e_meia_noite(self):
        inicio = datetime(2026, 1, 1, 23, 59, 59)
        self.assertEqual(calcular_duracao(
            inicio=inicio, fim=inicio + timedelta(seconds=2.5)), 2.5)
        self.assertEqual(calcular_duracao(inicio=inicio, fim=inicio), 0)

    def test_fusos_diferentes(self):
        inicio = datetime(2026, 1, 1, 10, tzinfo=timezone.utc)
        fim = datetime(2026, 1, 1, 7, 0, 2, 500000,
                       tzinfo=timezone(timedelta(hours=-3)))
        self.assertEqual(calcular_duracao(inicio=inicio, fim=fim), 2.5)

    def test_duracao_invalida(self):
        for valor in (-1, float("nan"), float("inf"), float("-inf"),
                      Decimal("NaN"), Decimal("sNaN"), Decimal("Infinity")):
            with self.subTest(valor=valor), self.assertRaises(ValueError):
                calcular_duracao(duracao=valor)
        for valor in (True, "2", complex(2, 1)):
            with self.assertRaises(TypeError):
                calcular_duracao(duracao=valor)

    def test_combinacoes_invalidas(self):
        agora = datetime(2026, 1, 1)
        for parametros in ({}, {"inicio": agora}, {"fim": agora},
                           {"inicio": agora, "duracao": 0},
                           {"fim": agora, "duracao": 0},
                           {"inicio": agora, "fim": agora, "duracao": 0},
                           {"inicio": agora, "fim": agora - timedelta(seconds=1)},
                           {"inicio": agora, "fim": agora.replace(tzinfo=timezone.utc)}):
            with self.subTest(parametros=parametros), self.assertRaises(ValueError):
                calcular_duracao(**parametros)
        with self.assertRaises(TypeError):
            calcular_duracao(inicio="ontem", fim="hoje")


class TestCusto(unittest.TestCase):
    def test_calculo_manual(self):
        # Preços exclusivos deste teste; não representam modelos reais.
        custo = calcular_custo(450, 200, Decimal("0.000002"), Decimal("0.000004"))
        self.assertEqual(custo, Decimal("0.0017"))
        self.assertIsInstance(custo, Decimal)

    def test_custo_zero(self):
        self.assertEqual(calcular_custo(0, 0, Decimal("2"), Decimal("4")), 0)
        self.assertEqual(calcular_custo(450, 200, Decimal("0"), Decimal("0")), 0)

    def test_precos_invalidos(self):
        for preco, erro in ((Decimal("-1"), ValueError),
                            (Decimal("NaN"), ValueError),
                            (Decimal("sNaN"), ValueError),
                            (Decimal("Infinity"), ValueError),
                            (Decimal("-Infinity"), ValueError),
                            (None, TypeError), (0.5, TypeError),
                            (True, TypeError), ("0.5", TypeError)):
            for entrada, saida in ((preco, Decimal("0")), (Decimal("0"), preco)):
                with self.subTest(preco=preco), self.assertRaises(erro):
                    calcular_custo(1, 1, entrada, saida)

    def test_tokens_invalidos(self):
        for valor, erro in ((-1, ValueError), (None, TypeError),
                            (1.5, TypeError), (True, TypeError)):
            for entrada, saida in ((valor, 1), (1, valor)):
                with self.assertRaises(erro):
                    calcular_custo(entrada, saida, Decimal("0"), Decimal("0"))


if __name__ == "__main__":
    unittest.main()
