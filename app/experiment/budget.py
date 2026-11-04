"""Controle de orçamento global acumulado para lotes de experimentos.

O _ClienteComOrcamento em runner.py controla o gasto *por experimento*.
Este módulo controla o gasto *do lote inteiro*, persistindo em disco para
permitir retomada segura sem zerar o orçamento acumulado.

Custo desconhecido (timeout sem resposta):
  Quando uma chamada termina sem retornar tokens (ReadTimeout, ConnectTimeout),
  o custo real não pode ser calculado. O valor é registrado como None e o
  controlador trata isso de forma conservadora: o gasto acumulado não aumenta,
  mas o evento é registrado e reportado.

Controle preventivo:
  A verificação ocorre ANTES de iniciar um novo experimento, usando o gasto
  acumulado até o momento. Como o custo real só é conhecido após a resposta,
  o teto global não é exato — o último experimento que ultrapassar o orçamento
  será concluído antes do bloqueio.
"""

from __future__ import annotations

import json
import os
from decimal import Decimal
from pathlib import Path
from typing import Any


ARQUIVO_ESTADO_PADRAO = "results/orcamento_global.json"


class OrcamentoGlobalExcedido(RuntimeError):
    """Levantada quando o gasto acumulado do lote ultrapassa o teto global."""

    def __init__(self, gasto: Decimal, limite: Decimal) -> None:
        self.gasto = gasto
        self.limite = limite
        super().__init__(
            f"Orçamento global excedido: gasto acumulado ${gasto:.6f} >= teto ${limite:.2f}. "
            "Nenhum novo experimento será iniciado. "
            "Resultados anteriores foram preservados."
        )


class ControladorOrcamentoGlobal:
    """Rastreia custo acumulado de todos os experimentos de um lote.

    Persiste o estado em disco para retomada segura após interrupção.
    Thread-safety: não implementada — use uma instância por processo.

    Parâmetros
    ----------
    limite_usd      : teto global em USD (Decimal). None = sem limite global.
    arquivo_estado  : caminho do JSON de persistência.
    """

    def __init__(
        self,
        limite_usd: Decimal | None,
        arquivo_estado: str = ARQUIVO_ESTADO_PADRAO,
    ) -> None:
        self._limite = limite_usd
        self._arquivo = Path(arquivo_estado)
        self._estado = self._carregar_ou_criar()

    # ------------------------------------------------------------------
    # Persistência
    # ------------------------------------------------------------------

    def _carregar_ou_criar(self) -> dict[str, Any]:
        if self._arquivo.exists():
            try:
                with self._arquivo.open(encoding="utf-8") as f:
                    dados = json.load(f)
                # Valida campos obrigatórios
                dados.setdefault("gasto_acumulado_usd", "0")
                dados.setdefault("chamadas_com_custo_desconhecido", 0)
                dados.setdefault("experimentos_registrados", [])
                dados.setdefault("limite_usd", str(self._limite) if self._limite else None)
                return dados
            except Exception:
                pass
        return {
            "gasto_acumulado_usd": "0",
            "chamadas_com_custo_desconhecido": 0,
            "experimentos_registrados": [],
            "limite_usd": str(self._limite) if self._limite else None,
        }

    def _salvar(self) -> None:
        self._arquivo.parent.mkdir(parents=True, exist_ok=True)
        with self._arquivo.open("w", encoding="utf-8") as f:
            json.dump(self._estado, f, ensure_ascii=False, indent=2)

    # ------------------------------------------------------------------
    # Propriedades
    # ------------------------------------------------------------------

    @property
    def gasto_acumulado(self) -> Decimal:
        return Decimal(self._estado["gasto_acumulado_usd"])

    @property
    def limite(self) -> Decimal | None:
        return self._limite

    @property
    def chamadas_com_custo_desconhecido(self) -> int:
        return int(self._estado.get("chamadas_com_custo_desconhecido", 0))

    @property
    def orcamento_disponivel(self) -> Decimal | None:
        """Retorna o saldo restante, ou None se não há limite global."""
        if self._limite is None:
            return None
        return self._limite - self.gasto_acumulado

    # ------------------------------------------------------------------
    # Verificação preventiva
    # ------------------------------------------------------------------

    def verificar_antes_de_iniciar(self, custo_estimado: Decimal = Decimal("0")) -> None:
        """Levanta OrcamentoGlobalExcedido se não houver saldo suficiente.

        Verifica apenas o gasto já REGISTRADO (experimentos concluídos).
        Para checar dentro de iterações agentic em andamento, use
        verificar_com_pendente(gasto_atual_do_experimento).
        """
        if self._limite is None:
            return
        gasto = self.gasto_acumulado
        if gasto >= self._limite:
            raise OrcamentoGlobalExcedido(gasto, self._limite)
        if custo_estimado > 0 and (gasto + custo_estimado) > self._limite:
            raise OrcamentoGlobalExcedido(gasto + custo_estimado, self._limite)

    def verificar_com_pendente(self, gasto_pendente: Decimal) -> None:
        """Levanta OrcamentoGlobalExcedido somando gasto registrado + pendente.

        Usado dentro de iterações agentic: gasto_pendente é o custo acumulado
        pelo _ClienteComOrcamento até o momento dentro do experimento atual.
        Isso impede que iterações adicionais ultrapassem o teto global mesmo
        que o custo do experimento atual ainda não tenha sido registrado.
        """
        if self._limite is None:
            return
        gasto_total = self.gasto_acumulado + gasto_pendente
        if gasto_total >= self._limite:
            raise OrcamentoGlobalExcedido(gasto_total, self._limite)

    # ------------------------------------------------------------------
    # Registro de resultados
    # ------------------------------------------------------------------

    def registrar_experimento(
        self,
        experiment_id: str,
        custo_usd: Decimal | None,
        modelo: str,
        estrategia: str,
        task_id: str,
        repeticao: int,
        status: str,
        motivo_interrupcao: str | None = None,
    ) -> None:
        """Registra um experimento concluído (com ou sem custo conhecido).

        custo_usd = None indica custo desconhecido (timeout sem resposta).
        """
        if custo_usd is not None:
            novo_gasto = self.gasto_acumulado + custo_usd
            self._estado["gasto_acumulado_usd"] = str(novo_gasto)
        else:
            self._estado["chamadas_com_custo_desconhecido"] = (
                self._estado.get("chamadas_com_custo_desconhecido", 0) + 1
            )

        self._estado["experimentos_registrados"].append({
            "experiment_id": experiment_id,
            "custo_usd": str(custo_usd) if custo_usd is not None else None,
            "custo_desconhecido": custo_usd is None,
            "modelo": modelo,
            "estrategia": estrategia,
            "task_id": task_id,
            "repeticao": repeticao,
            "status": status,
            "motivo_interrupcao": motivo_interrupcao,
        })
        self._salvar()

    # ------------------------------------------------------------------
    # Relatório
    # ------------------------------------------------------------------

    def resumo(self) -> str:
        desconhecidos = self.chamadas_com_custo_desconhecido
        n = len(self._estado["experimentos_registrados"])
        gasto = self.gasto_acumulado
        linhas = [
            f"Orçamento global — gasto acumulado: ${gasto:.6f} USD",
            f"  Experimentos registrados: {n}",
        ]
        if desconhecidos:
            linhas.append(
                f"  ⚠  {desconhecidos} chamada(s) com custo desconhecido (timeout sem resposta)"
            )
        if self._limite is not None:
            saldo = self._limite - gasto
            linhas.append(f"  Teto global: ${self._limite:.2f} USD")
            linhas.append(f"  Saldo restante: ${saldo:.6f} USD")
        else:
            linhas.append("  Teto global: não configurado")
        return "\n".join(linhas)
