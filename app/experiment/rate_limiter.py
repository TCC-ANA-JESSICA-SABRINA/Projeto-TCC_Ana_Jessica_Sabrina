"""Controle de rate limits para a API Gemini.

Implementa pausas preventivas com base em RPM, TPM e RPD configurados.
Os limites são CONFIGURÁVEIS e NÃO assumem valores padrão da conta real —
verifique os limites da sua conta em https://ai.google.dev/gemini-api/docs/rate-limits
antes de preencher GEMINI_LIMITE_RPM/TPM/RPD em config.py.

Comportamento:
  - Sem limites configurados (None): sem controle preventivo; reage ao 429.
  - Com limites: pausa preventivamente quando o uso acumulado se aproximar.
  - 429 recebido: registra, respeita Retry-After quando presente, não retenta.
  - Quota diária esgotada (RPD): levanta QuotaDiariaEsgotada → interrompe lote.
"""

from __future__ import annotations

import time
from collections import deque
from decimal import Decimal
from typing import Deque


class RateLimitExcedido(RuntimeError):
    """Levantada quando a API retorna 429 e não há Retry-After aceitável."""

    def __init__(self, retry_after_s: float | None = None) -> None:
        self.retry_after_s = retry_after_s
        msg = "API retornou 429 (rate limit)."
        if retry_after_s is not None:
            msg += f" Retry-After: {retry_after_s:.1f}s."
        msg += " Interrompendo — não serão feitas novas tentativas automáticas."
        super().__init__(msg)


class QuotaDiariaEsgotada(RuntimeError):
    """Levantada quando o RPD foi atingido — interrompe o lote do dia."""

    def __init__(self, usadas: int, limite: int) -> None:
        self.usadas = usadas
        self.limite = limite
        super().__init__(
            f"Quota diária do Gemini atingida: {usadas}/{limite} requisições. "
            "Interrompendo lote — retome amanhã ou após reset da quota."
        )


class GeminiRateLimiter:
    """Controla RPM, TPM e RPD para chamadas ao Gemini.

    Uso
    ---
    limiter = GeminiRateLimiter(rpm=15, tpm=1_000_000, rpd=1_500)
    limiter.antes_da_chamada(tokens_estimados=55_000)
    # ... faz a chamada ...
    limiter.apos_chamada_ok(tokens_reais=55_000)
    # ou:
    limiter.apos_erro_429(retry_after_s=60.0)  # levanta RateLimitExcedido

    Parâmetros None desativam o controle daquele limite.
    """

    def __init__(
        self,
        rpm: int | None,
        tpm: int | None,
        rpd: int | None,
        pausa_entre_chamadas_s: float = 0.0,
    ) -> None:
        self._rpm = rpm
        self._tpm = tpm
        self._rpd = rpd
        self._pausa = pausa_entre_chamadas_s

        # Janelas deslizantes de 60 segundos
        self._timestamps_rpm: Deque[float] = deque()
        self._tokens_tpm: Deque[tuple[float, int]] = deque()  # (timestamp, tokens)

        # Contador diário (reinicia a cada instância; para persistência use BatchRegistry)
        self._req_dia: int = 0

        self._ultimo_chamada: float = 0.0

    # ------------------------------------------------------------------
    # Verificação preventiva (antes da chamada)
    # ------------------------------------------------------------------

    def antes_da_chamada(self, tokens_estimados: int = 0) -> None:
        """Pausa se necessário para respeitar RPM/TPM. Levanta se RPD atingido."""
        agora = time.monotonic()

        # Pausa mínima entre chamadas
        if self._pausa > 0:
            decorrido = agora - self._ultimo_chamada
            if decorrido < self._pausa:
                time.sleep(self._pausa - decorrido)
            agora = time.monotonic()

        # RPD (quota diária)
        if self._rpd is not None and self._req_dia >= self._rpd:
            raise QuotaDiariaEsgotada(self._req_dia, self._rpd)

        # RPM — janela deslizante de 60s
        if self._rpm is not None:
            self._limpar_janela_rpm(agora)
            if len(self._timestamps_rpm) >= self._rpm:
                mais_antigo = self._timestamps_rpm[0]
                espera = 60.0 - (agora - mais_antigo)
                if espera > 0:
                    time.sleep(espera)
                agora = time.monotonic()
                self._limpar_janela_rpm(agora)

        # TPM — janela deslizante de 60s
        if self._tpm is not None and tokens_estimados > 0:
            self._limpar_janela_tpm(agora)
            tokens_na_janela = sum(t for _, t in self._tokens_tpm)
            if tokens_na_janela + tokens_estimados > self._tpm:
                mais_antigo = self._tokens_tpm[0][0] if self._tokens_tpm else agora
                espera = 60.0 - (agora - mais_antigo)
                if espera > 0:
                    time.sleep(espera)
                agora = time.monotonic()
                self._limpar_janela_tpm(agora)

    # ------------------------------------------------------------------
    # Registro pós-chamada
    # ------------------------------------------------------------------

    def apos_chamada_ok(self, tokens_reais: int = 0) -> None:
        """Registra chamada bem-sucedida nas janelas RPM/TPM/RPD."""
        agora = time.monotonic()
        self._timestamps_rpm.append(agora)
        if tokens_reais > 0:
            self._tokens_tpm.append((agora, tokens_reais))
        self._req_dia += 1
        self._ultimo_chamada = agora

    def apos_erro_429(self, retry_after_s: float | None = None) -> None:
        """Registra erro 429. Levanta RateLimitExcedido (sem retry automático)."""
        self._ultimo_chamada = time.monotonic()
        raise RateLimitExcedido(retry_after_s=retry_after_s)

    def apos_erro_timeout(self) -> None:
        """Registra timeout sem resposta — custo desconhecido; não contabiliza RPM/TPM."""
        self._ultimo_chamada = time.monotonic()

    # ------------------------------------------------------------------
    # Utilitários
    # ------------------------------------------------------------------

    def _limpar_janela_rpm(self, agora: float) -> None:
        while self._timestamps_rpm and agora - self._timestamps_rpm[0] >= 60.0:
            self._timestamps_rpm.popleft()

    def _limpar_janela_tpm(self, agora: float) -> None:
        while self._tokens_tpm and agora - self._tokens_tpm[0][0] >= 60.0:
            self._tokens_tpm.popleft()

    @property
    def requisicoes_no_dia(self) -> int:
        return self._req_dia

    def status(self) -> str:
        linhas = ["Rate limiter Gemini:"]
        if self._rpm:
            linhas.append(f"  RPM: {len(self._timestamps_rpm)}/{self._rpm} (janela 60s)")
        else:
            linhas.append("  RPM: sem controle preventivo")
        if self._tpm:
            tokens = sum(t for _, t in self._tokens_tpm)
            linhas.append(f"  TPM: {tokens}/{self._tpm} tokens (janela 60s)")
        else:
            linhas.append("  TPM: sem controle preventivo")
        if self._rpd:
            linhas.append(f"  RPD: {self._req_dia}/{self._rpd} requisições no dia")
        else:
            linhas.append("  RPD: sem controle preventivo")
        return "\n".join(linhas)


def criar_rate_limiter_gemini() -> GeminiRateLimiter:
    """Instancia GeminiRateLimiter com os limites configurados em config.py."""
    from app.config import (
        GEMINI_LIMITE_RPD,
        GEMINI_LIMITE_RPM,
        GEMINI_LIMITE_TPM,
        GEMINI_PAUSA_ENTRE_CHAMADAS_S,
    )
    return GeminiRateLimiter(
        rpm=GEMINI_LIMITE_RPM,
        tpm=GEMINI_LIMITE_TPM,
        rpd=GEMINI_LIMITE_RPD,
        pausa_entre_chamadas_s=GEMINI_PAUSA_ENTRE_CHAMADAS_S,
    )
