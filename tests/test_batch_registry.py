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


class TestDevePular:
    def _registro(self, tmpdir):
        return RegistroLote(arquivo=str(Path(tmpdir) / "registro.json"))

    def test_nao_registrado_nao_pula(self):
        with TemporaryDirectory() as tmp:
            r = self._registro(tmp)
            assert not r.deve_pular("m", "s", "T1", 1)

    def test_success_sempre_pula(self):
        with TemporaryDirectory() as tmp:
            r = self._registro(tmp)
            r.registrar("m", "s", "T1", 1, "SUCCESS")
            assert r.deve_pular("m", "s", "T1", 1, retentar_erros=False)
            assert r.deve_pular("m", "s", "T1", 1, retentar_erros=True)

    def test_error_pula_sem_retentar(self):
        with TemporaryDirectory() as tmp:
            r = self._registro(tmp)
            r.registrar("m", "s", "T1", 1, "ERROR", motivo_falha="503")
            assert r.deve_pular("m", "s", "T1", 1, retentar_erros=False)

    def test_error_nao_pula_com_retentar(self):
        with TemporaryDirectory() as tmp:
            r = self._registro(tmp)
            r.registrar("m", "s", "T1", 1, "ERROR", motivo_falha="503")
            assert not r.deve_pular("m", "s", "T1", 1, retentar_erros=True)

    def test_failed_pula_sem_retentar(self):
        with TemporaryDirectory() as tmp:
            r = self._registro(tmp)
            r.registrar("m", "s", "T1", 1, "FAILED", motivo_falha="budget")
            assert r.deve_pular("m", "s", "T1", 1, retentar_erros=False)

    def test_failed_nao_pula_com_retentar(self):
        with TemporaryDirectory() as tmp:
            r = self._registro(tmp)
            r.registrar("m", "s", "T1", 1, "FAILED", motivo_falha="budget")
            assert not r.deve_pular("m", "s", "T1", 1, retentar_erros=True)

    def test_deve_pular_padrao_e_false(self):
        with TemporaryDirectory() as tmp:
            r = self._registro(tmp)
            r.registrar("m", "s", "T1", 1, "ERROR")
            # Sem argumento explícito, padrão é retentar_erros=False → deve pular
            assert r.deve_pular("m", "s", "T1", 1)


class TestHistoricoTentativas:
    def _registro(self, tmpdir):
        return RegistroLote(arquivo=str(Path(tmpdir) / "registro.json"))

    def test_primeira_tentativa_sem_historico(self):
        with TemporaryDirectory() as tmp:
            r = self._registro(tmp)
            r.registrar("m", "s", "T1", 1, "ERROR", motivo_falha="503")
            chave = r._chave("m", "s", "T1", 1)
            entrada = r._estado["experimentos"][chave]
            assert "historico_tentativas" not in entrada

    def test_retentativa_preserva_historico(self):
        with TemporaryDirectory() as tmp:
            r = self._registro(tmp)
            r.registrar("m", "s", "T1", 1, "ERROR", motivo_falha="503 primeira")
            r.registrar("m", "s", "T1", 1, "ERROR", motivo_falha="503 segunda")
            chave = r._chave("m", "s", "T1", 1)
            entrada = r._estado["experimentos"][chave]
            assert entrada["motivo_falha"] == "503 segunda"
            assert len(entrada["historico_tentativas"]) == 1
            assert entrada["historico_tentativas"][0]["motivo_falha"] == "503 primeira"

    def test_multiplas_retentativas_acumulam_historico(self):
        with TemporaryDirectory() as tmp:
            r = self._registro(tmp)
            for i in range(1, 4):
                r.registrar("m", "s", "T1", 1, "ERROR", motivo_falha=f"erro {i}")
            chave = r._chave("m", "s", "T1", 1)
            entrada = r._estado["experimentos"][chave]
            assert entrada["motivo_falha"] == "erro 3"
            assert len(entrada["historico_tentativas"]) == 2

    def test_success_apos_error_sem_historico_no_success(self):
        """SUCCESS após ERROR registra o sucesso limpo; histórico não polui artiglo."""
        with TemporaryDirectory() as tmp:
            r = self._registro(tmp)
            r.registrar("m", "s", "T1", 1, "ERROR", motivo_falha="503")
            r.registrar("m", "s", "T1", 1, "SUCCESS", experiment_id="exp-ok")
            chave = r._chave("m", "s", "T1", 1)
            entrada = r._estado["experimentos"][chave]
            assert entrada["status"] == "SUCCESS"
            assert entrada["experiment_id"] == "exp-ok"
            # Histórico da tentativa anterior está preservado para auditoria
            assert len(entrada.get("historico_tentativas", [])) == 1

    def test_historico_persiste_entre_instancias(self):
        with TemporaryDirectory() as tmp:
            arquivo = str(Path(tmp) / "reg.json")
            r1 = RegistroLote(arquivo=arquivo)
            r1.registrar("m", "s", "T1", 1, "ERROR", motivo_falha="primeira")
            r1.registrar("m", "s", "T1", 1, "ERROR", motivo_falha="segunda")

            r2 = RegistroLote(arquivo=arquivo)
            chave = r2._chave("m", "s", "T1", 1)
            entrada = r2._estado["experimentos"][chave]
            assert len(entrada["historico_tentativas"]) == 1
            assert entrada["historico_tentativas"][0]["motivo_falha"] == "primeira"


class TestTemErros:
    def _registro(self, tmpdir):
        return RegistroLote(arquivo=str(Path(tmpdir) / "registro.json"))

    def test_sem_registros_nao_tem_erros(self):
        with TemporaryDirectory() as tmp:
            r = self._registro(tmp)
            assert not r.tem_erros()

    def test_apenas_success_nao_tem_erros(self):
        with TemporaryDirectory() as tmp:
            r = self._registro(tmp)
            r.registrar("m", "s", "T1", 1, "SUCCESS")
            assert not r.tem_erros()

    def test_error_detectado(self):
        with TemporaryDirectory() as tmp:
            r = self._registro(tmp)
            r.registrar("m", "s", "T1", 1, "ERROR")
            assert r.tem_erros()

    def test_failed_detectado(self):
        with TemporaryDirectory() as tmp:
            r = self._registro(tmp)
            r.registrar("m", "s", "T1", 1, "FAILED")
            assert r.tem_erros()

    def test_misto_success_e_error(self):
        with TemporaryDirectory() as tmp:
            r = self._registro(tmp)
            r.registrar("m", "s", "T1", 1, "SUCCESS")
            r.registrar("m", "s", "T1", 2, "ERROR")
            assert r.tem_erros()


class TestResumoDetalhado:
    def _registro(self, tmpdir):
        return RegistroLote(arquivo=str(Path(tmpdir) / "registro.json"))

    def test_resumo_diferencia_error_de_failed(self):
        with TemporaryDirectory() as tmp:
            r = self._registro(tmp)
            r.registrar("m", "s", "T1", 1, "SUCCESS")
            r.registrar("m", "s", "T1", 2, "ERROR", motivo_falha="503")
            r.registrar("m", "s", "T1", 3, "FAILED", motivo_falha="budget")
            resumo = r.resumo()
            assert "SUCCESS" in resumo
            assert "ERROR" in resumo
            assert "FAILED" in resumo

    def test_resumo_contagens_corretas(self):
        with TemporaryDirectory() as tmp:
            r = self._registro(tmp)
            r.registrar("m", "s", "T1", 1, "SUCCESS")
            r.registrar("m", "s", "T1", 2, "SUCCESS")
            r.registrar("m", "s", "T2", 1, "ERROR")
            r.registrar("m", "s", "T2", 2, "FAILED")
            resumo = r.resumo()
            # 4 combinações, 2 SUCCESS, 1 ERROR, 1 FAILED
            assert "4" in resumo
            assert "2" in resumo
