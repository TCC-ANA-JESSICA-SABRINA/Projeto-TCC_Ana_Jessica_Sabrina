"""Testes do controlador de orçamento global."""

import json
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from app.experiment.budget import (
    ControladorOrcamentoGlobal,
    OrcamentoGlobalExcedido,
)


class TestControladorOrcamentoGlobal:
    def _ctrl(self, limite=None, tmpdir=None):
        arquivo = str(Path(tmpdir) / "orcamento.json") if tmpdir else None
        if arquivo is None:
            import tempfile
            tmpdir = tempfile.mkdtemp()
            arquivo = str(Path(tmpdir) / "orcamento.json")
        return ControladorOrcamentoGlobal(limite_usd=limite, arquivo_estado=arquivo)

    def test_gasto_inicial_zero(self):
        with TemporaryDirectory() as tmp:
            ctrl = self._ctrl(tmpdir=tmp)
            assert ctrl.gasto_acumulado == Decimal("0")

    def test_sem_limite_nao_bloqueia(self):
        with TemporaryDirectory() as tmp:
            ctrl = self._ctrl(limite=None, tmpdir=tmp)
            ctrl.verificar_antes_de_iniciar()  # não levanta

    def test_com_limite_bloqueia_quando_excede(self):
        with TemporaryDirectory() as tmp:
            ctrl = self._ctrl(limite=Decimal("1.00"), tmpdir=tmp)
            ctrl.registrar_experimento(
                "exp1", Decimal("1.50"), "m", "s", "T1", 1, "SUCCESS"
            )
            with pytest.raises(OrcamentoGlobalExcedido) as exc_info:
                ctrl.verificar_antes_de_iniciar()
            assert exc_info.value.gasto == Decimal("1.50")
            assert exc_info.value.limite == Decimal("1.00")

    def test_estimativa_bloqueia_preventivamente(self):
        with TemporaryDirectory() as tmp:
            ctrl = self._ctrl(limite=Decimal("1.00"), tmpdir=tmp)
            ctrl.registrar_experimento(
                "exp1", Decimal("0.90"), "m", "s", "T1", 1, "SUCCESS"
            )
            # saldo = 0.10, estimativa = 0.20 → bloqueia
            with pytest.raises(OrcamentoGlobalExcedido):
                ctrl.verificar_antes_de_iniciar(custo_estimado=Decimal("0.20"))

    def test_custo_desconhecido_registrado(self):
        with TemporaryDirectory() as tmp:
            ctrl = self._ctrl(tmpdir=tmp)
            ctrl.registrar_experimento(
                "exp1", None, "gemini", "ss", "T1", 1, "ERROR"
            )
            assert ctrl.chamadas_com_custo_desconhecido == 1
            assert ctrl.gasto_acumulado == Decimal("0")

    def test_custo_desconhecido_nao_conta_no_gasto(self):
        with TemporaryDirectory() as tmp:
            ctrl = self._ctrl(limite=Decimal("0.50"), tmpdir=tmp)
            # Adiciona gasto real de 0.40 + custo desconhecido
            ctrl.registrar_experimento("e1", Decimal("0.40"), "m", "s", "T1", 1, "SUCCESS")
            ctrl.registrar_experimento("e2", None, "m", "s", "T1", 2, "ERROR")
            # Gasto real = 0.40, ainda abaixo de 0.50
            ctrl.verificar_antes_de_iniciar()  # não levanta

    def test_persistencia_e_retomada(self):
        with TemporaryDirectory() as tmp:
            arquivo = str(Path(tmp) / "orc.json")
            ctrl1 = ControladorOrcamentoGlobal(Decimal("5.00"), arquivo)
            ctrl1.registrar_experimento("e1", Decimal("1.00"), "m", "s", "T1", 1, "SUCCESS")
            ctrl1.registrar_experimento("e2", Decimal("0.50"), "m", "s", "T1", 2, "SUCCESS")

            # Retoma com nova instância
            ctrl2 = ControladorOrcamentoGlobal(Decimal("5.00"), arquivo)
            assert ctrl2.gasto_acumulado == Decimal("1.50")
            assert len(ctrl2._estado["experimentos_registrados"]) == 2

    def test_resumo_contem_gasto(self):
        with TemporaryDirectory() as tmp:
            ctrl = self._ctrl(limite=Decimal("5.00"), tmpdir=tmp)
            ctrl.registrar_experimento("e1", Decimal("0.14"), "m", "s", "T1", 1, "SUCCESS")
            resumo = ctrl.resumo()
            assert "0.14" in resumo
            assert "5.00" in resumo

    def test_orcamento_disponivel_com_limite(self):
        with TemporaryDirectory() as tmp:
            ctrl = self._ctrl(limite=Decimal("5.00"), tmpdir=tmp)
            ctrl.registrar_experimento("e1", Decimal("1.00"), "m", "s", "T1", 1, "SUCCESS")
            assert ctrl.orcamento_disponivel == Decimal("4.00")

    def test_orcamento_disponivel_sem_limite(self):
        with TemporaryDirectory() as tmp:
            ctrl = self._ctrl(limite=None, tmpdir=tmp)
            assert ctrl.orcamento_disponivel is None

    def test_verificar_com_pendente_bloqueia(self):
        """verificar_com_pendente deve somar gasto registrado + pendente do experimento."""
        with TemporaryDirectory() as tmp:
            ctrl = self._ctrl(limite=Decimal("1.00"), tmpdir=tmp)
            ctrl.registrar_experimento("e1", Decimal("0.80"), "m", "s", "T1", 1, "SUCCESS")
            # gasto registrado = 0.80, pendente = 0.25 → total = 1.05 >= 1.00 → bloqueia
            with pytest.raises(OrcamentoGlobalExcedido) as exc_info:
                ctrl.verificar_com_pendente(Decimal("0.25"))
            assert exc_info.value.gasto == Decimal("1.05")

    def test_verificar_com_pendente_nao_bloqueia_abaixo(self):
        """verificar_com_pendente não deve bloquear quando total ainda abaixo do teto."""
        with TemporaryDirectory() as tmp:
            ctrl = self._ctrl(limite=Decimal("1.00"), tmpdir=tmp)
            ctrl.registrar_experimento("e1", Decimal("0.70"), "m", "s", "T1", 1, "SUCCESS")
            # gasto registrado = 0.70, pendente = 0.20 → total = 0.90 < 1.00 → não bloqueia
            ctrl.verificar_com_pendente(Decimal("0.20"))  # não levanta

    def test_verificar_com_pendente_sem_limite_nao_bloqueia(self):
        """Com limite=None, verificar_com_pendente não deve levantar."""
        with TemporaryDirectory() as tmp:
            ctrl = self._ctrl(limite=None, tmpdir=tmp)
            ctrl.verificar_com_pendente(Decimal("999999"))  # não levanta
