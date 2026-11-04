"""Testes do registro de lote (retomada segura)."""

from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from app.experiment.batch_registry import RegistroLote


class TestRegistroLote:
    def _registro(self, tmpdir):
        return RegistroLote(arquivo=str(Path(tmpdir) / "registro.json"))

    def test_nao_concluido_inicialmente(self):
        with TemporaryDirectory() as tmp:
            r = self._registro(tmp)
            assert not r.ja_concluido("m", "s", "T1", 1)

    def test_registra_e_reconhece_concluido(self):
        with TemporaryDirectory() as tmp:
            r = self._registro(tmp)
            r.registrar("m", "s", "T1", 1, "SUCCESS", experiment_id="abc")
            assert r.ja_concluido("m", "s", "T1", 1)

    def test_falha_nao_e_concluido(self):
        with TemporaryDirectory() as tmp:
            r = self._registro(tmp)
            r.registrar("m", "s", "T1", 1, "FAILED")
            assert not r.ja_concluido("m", "s", "T1", 1)

    def test_success_nao_e_sobrescrito(self):
        with TemporaryDirectory() as tmp:
            r = self._registro(tmp)
            r.registrar("m", "s", "T1", 1, "SUCCESS", experiment_id="original")
            r.registrar("m", "s", "T1", 1, "FAILED", motivo_falha="tentativa de sobrescrita")
            # Deve continuar como SUCCESS
            assert r.ja_concluido("m", "s", "T1", 1)
            chave = r._chave("m", "s", "T1", 1)
            assert r._estado["experimentos"][chave]["status"] == "SUCCESS"
            assert r._estado["experimentos"][chave]["experiment_id"] == "original"

    def test_persistencia_entre_instancias(self):
        with TemporaryDirectory() as tmp:
            arquivo = str(Path(tmp) / "reg.json")
            r1 = RegistroLote(arquivo=arquivo)
            r1.registrar("m", "s", "T1", 1, "SUCCESS", experiment_id="xyz")
            r1.registrar("m", "s", "T2", 1, "FAILED")

            r2 = RegistroLote(arquivo=arquivo)
            assert r2.ja_concluido("m", "s", "T1", 1)
            assert not r2.ja_concluido("m", "s", "T2", 1)

    def test_pendentes_filtra_concluidos(self):
        with TemporaryDirectory() as tmp:
            r = self._registro(tmp)
            r.registrar("m", "s", "T1", 1, "SUCCESS")
            combinacoes = [("m", "s", "T1", 1), ("m", "s", "T1", 2), ("m", "s", "T2", 1)]
            pendentes = r.pendentes(combinacoes)
            assert ("m", "s", "T1", 1) not in pendentes
            assert ("m", "s", "T1", 2) in pendentes
            assert ("m", "s", "T2", 1) in pendentes

    def test_combinacoes_distintas_sao_independentes(self):
        with TemporaryDirectory() as tmp:
            r = self._registro(tmp)
            r.registrar("m1", "s", "T1", 1, "SUCCESS")
            assert r.ja_concluido("m1", "s", "T1", 1)
            assert not r.ja_concluido("m2", "s", "T1", 1)
            assert not r.ja_concluido("m1", "agentic", "T1", 1)
            assert not r.ja_concluido("m1", "s", "T1", 2)

    def test_resumo(self):
        with TemporaryDirectory() as tmp:
            r = self._registro(tmp)
            r.registrar("m", "s", "T1", 1, "SUCCESS")
            r.registrar("m", "s", "T1", 2, "FAILED")
            resumo = r.resumo()
            assert "2" in resumo
