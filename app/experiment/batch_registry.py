"""Registro de estado do lote para retomada segura de experimentos.

Persiste em disco quais combinações (modelo, estratégia, tarefa, repetição)
já foram concluídas, falharam ou estão pendentes.

Regras:
  - Concluído com SUCCESS → nunca repete.
  - Falhou → registra falha; não repete automaticamente sem regra explícita.
  - Piloto (is_pilot=True) → salvo em registro separado; nunca conta como oficial.
  - Arquivos de resultado nunca são sobrescritos.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


ARQUIVO_LOTE_PADRAO = "results/registro_lote.json"
ARQUIVO_PILOTO_PADRAO = "results/registro_pilotos.json"

# Chave que identifica univocamente uma combinação no lote oficial
_CombKey = tuple[str, str, str, int]  # (modelo, estratégia, task_id, repetição)


class RegistroLote:
    """Rastreia quais experimentos foram concluídos, falharam ou estão pendentes.

    Parâmetros
    ----------
    arquivo : caminho do JSON de estado (criado na primeira escrita).
    """

    def __init__(self, arquivo: str = ARQUIVO_LOTE_PADRAO) -> None:
        self._arquivo = Path(arquivo)
        self._estado = self._carregar_ou_criar()

    # ------------------------------------------------------------------
    # Persistência
    # ------------------------------------------------------------------

    def _carregar_ou_criar(self) -> dict[str, Any]:
        if self._arquivo.exists():
            try:
                with self._arquivo.open(encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {"experimentos": {}}

    def _salvar(self) -> None:
        self._arquivo.parent.mkdir(parents=True, exist_ok=True)
        with self._arquivo.open("w", encoding="utf-8") as f:
            json.dump(self._estado, f, ensure_ascii=False, indent=2)

    # ------------------------------------------------------------------
    # Chave
    # ------------------------------------------------------------------

    @staticmethod
    def _chave(modelo: str, estrategia: str, task_id: str, repeticao: int) -> str:
        return f"{modelo}|{estrategia}|{task_id}|{repeticao}"

    # ------------------------------------------------------------------
    # Consultas
    # ------------------------------------------------------------------

    def ja_concluido(
        self, modelo: str, estrategia: str, task_id: str, repeticao: int
    ) -> bool:
        """Retorna True se a combinação foi concluída com SUCCESS."""
        chave = self._chave(modelo, estrategia, task_id, repeticao)
        entrada = self._estado["experimentos"].get(chave)
        return entrada is not None and entrada.get("status") == "SUCCESS"

    def deve_pular(
        self,
        modelo: str,
        estrategia: str,
        task_id: str,
        repeticao: int,
        retentar_erros: bool = False,
    ) -> bool:
        """Retorna True se a combinação deve ser pulada no loop de execução.

        Regras:
          - SUCCESS → sempre pula (experimento concluído, nunca repete).
          - ERROR / FAILED → pula se retentar_erros=False (padrão);
            executa novamente apenas se retentar_erros=True foi explicitamente
            solicitado pelo usuário.
          - Ausente → não pula (ainda não tentado).

        As três repetições experimentais (repeticao=1,2,3) são independentes:
        a política se aplica a cada combinação individualmente.
        """
        chave = self._chave(modelo, estrategia, task_id, repeticao)
        entrada = self._estado["experimentos"].get(chave)
        if entrada is None:
            return False
        status = entrada.get("status")
        if status == "SUCCESS":
            return True
        return status in ("ERROR", "FAILED") and not retentar_erros

    def status_combinacao(
        self, modelo: str, estrategia: str, task_id: str, repeticao: int
    ) -> str | None:
        """Retorna o status registrado ('SUCCESS', 'FAILED', 'ERROR') ou None."""
        chave = self._chave(modelo, estrategia, task_id, repeticao)
        entrada = self._estado["experimentos"].get(chave)
        return entrada.get("status") if entrada else None

    def tem_erros(self) -> bool:
        """Retorna True se há qualquer combinação com status ERROR ou FAILED."""
        return any(
            v.get("status") in ("ERROR", "FAILED")
            for v in self._estado["experimentos"].values()
        )

    # ------------------------------------------------------------------
    # Registro
    # ------------------------------------------------------------------

    def registrar(
        self,
        modelo: str,
        estrategia: str,
        task_id: str,
        repeticao: int,
        status: str,
        experiment_id: str | None = None,
        motivo_falha: str | None = None,
    ) -> None:
        """Persiste o resultado de uma combinação.

        Regras de sobrescrita:
          - SUCCESS existente → nunca sobrescreve (resultado válido protegido).
          - ERROR/FAILED existente → move para historico_tentativas antes de registrar
            a nova tentativa, preservando o rastro completo sem perda de dados.
        """
        chave = self._chave(modelo, estrategia, task_id, repeticao)
        entrada_existente = self._estado["experimentos"].get(chave)
        if entrada_existente and entrada_existente.get("status") == "SUCCESS":
            return

        # Preserva histórico quando há retentativa após ERROR/FAILED
        historico: list[dict] = []
        if entrada_existente:
            # Mantém o histórico acumulado de tentativas anteriores
            historico = list(entrada_existente.get("historico_tentativas", []))
            # Move a entrada atual (sem o campo historico) para o histórico
            tentativa_anterior = {
                k: v for k, v in entrada_existente.items()
                if k != "historico_tentativas"
            }
            historico.append(tentativa_anterior)

        nova_entrada: dict[str, Any] = {
            "modelo": modelo,
            "estrategia": estrategia,
            "task_id": task_id,
            "repeticao": repeticao,
            "status": status,
            "experiment_id": experiment_id,
            "motivo_falha": motivo_falha,
        }
        if historico:
            nova_entrada["historico_tentativas"] = historico

        self._estado["experimentos"][chave] = nova_entrada
        self._salvar()

    # ------------------------------------------------------------------
    # Relatório
    # ------------------------------------------------------------------

    def pendentes(
        self, combinacoes: list[_CombKey]
    ) -> list[_CombKey]:
        """Retorna combinações que ainda não foram concluídas com SUCCESS."""
        return [
            (m, e, t, r)
            for m, e, t, r in combinacoes
            if not self.ja_concluido(m, e, t, r)
        ]

    def resumo(self) -> str:
        """Exibe contagem por status, diferenciando tipos de falha.

        SUCCESS  = experimento concluído (testes gerados e executados).
        ERROR    = falha de API/infraestrutura antes da geração (ex: 503, timeout).
        FAILED   = interrompido por controle interno (orçamento, rate limit).
        """
        exps = self._estado["experimentos"]
        total = len(exps)
        concluidos = sum(1 for v in exps.values() if v.get("status") == "SUCCESS")
        erros_api  = sum(1 for v in exps.values() if v.get("status") == "ERROR")
        interrompidos = sum(1 for v in exps.values() if v.get("status") == "FAILED")
        return (
            f"Registro do lote: {total} combinações registradas | "
            f"{concluidos} concluídas (SUCCESS) | "
            f"{erros_api} falhas de API (ERROR) | "
            f"{interrompidos} interrompidas (FAILED)"
        )
