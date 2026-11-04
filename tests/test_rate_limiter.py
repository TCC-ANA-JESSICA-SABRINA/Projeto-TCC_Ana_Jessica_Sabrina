"""Testes do rate limiter Gemini (RPM/TPM/RPD)."""

import time
import pytest

from app.experiment.rate_limiter import (
    GeminiRateLimiter,
    QuotaDiariaEsgotada,
    RateLimitExcedido,
)


class TestGeminiRateLimiter:
    def _limiter(self, rpm=None, tpm=None, rpd=None, pausa=0.0):
        return GeminiRateLimiter(rpm=rpm, tpm=tpm, rpd=rpd, pausa_entre_chamadas_s=pausa)

    def test_sem_limites_nao_bloqueia(self):
        l = self._limiter()
        l.antes_da_chamada(tokens_estimados=100_000)  # não levanta

    def test_rpd_bloqueia_quando_atingido(self):
        l = self._limiter(rpd=2)
        l.apos_chamada_ok(tokens_reais=100)
        l.apos_chamada_ok(tokens_reais=100)
        with pytest.raises(QuotaDiariaEsgotada) as exc_info:
            l.antes_da_chamada()
        assert exc_info.value.usadas == 2
        assert exc_info.value.limite == 2

    def test_rpd_contagem_incrementa(self):
        l = self._limiter(rpd=10)
        for _ in range(5):
            l.antes_da_chamada()
            l.apos_chamada_ok()
        assert l.requisicoes_no_dia == 5

    def test_erro_429_levanta_rate_limit_excedido(self):
        l = self._limiter()
        with pytest.raises(RateLimitExcedido) as exc_info:
            l.apos_erro_429(retry_after_s=60.0)
        assert exc_info.value.retry_after_s == 60.0

    def test_erro_429_sem_retry_after(self):
        l = self._limiter()
        with pytest.raises(RateLimitExcedido) as exc_info:
            l.apos_erro_429(retry_after_s=None)
        assert exc_info.value.retry_after_s is None

    def test_timeout_nao_contabiliza_no_rpm(self):
        l = self._limiter(rpd=10)
        l.antes_da_chamada()
        l.apos_erro_timeout()  # não contabiliza no contador
        assert l.requisicoes_no_dia == 0

    def test_status_sem_limites(self):
        l = self._limiter()
        status = l.status()
        assert "sem controle preventivo" in status

    def test_status_com_limites(self):
        l = self._limiter(rpm=15, tpm=1_000_000, rpd=1_500)
        l.apos_chamada_ok(tokens_reais=50_000)
        status = l.status()
        assert "15" in status
        assert "1500" in status

    def test_rpm_registra_chamadas_bem_sucedidas(self):
        l = self._limiter(rpm=100)
        for _ in range(3):
            l.antes_da_chamada()
            l.apos_chamada_ok(tokens_reais=1000)
        assert len(l._timestamps_rpm) == 3
