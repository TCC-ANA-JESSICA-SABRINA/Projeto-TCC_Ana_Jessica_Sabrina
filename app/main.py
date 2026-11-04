import json
from decimal import Decimal
from pathlib import Path


def exibir_menu():
    print("\n=== TCC: Comparação entre LLMs ===")
    print("1. Executar experimento")
    print("2. Consultar resultados")
    print("0. Sair")


def _selecionar_opcao(opcoes: list[str], titulo: str) -> str:
    print(f"\n{titulo}:")
    for i, item in enumerate(opcoes, 1):
        print(f"  {i}. {item}")
    while True:
        entrada = input("Escolha: ").strip()
        if entrada.isdigit() and 1 <= int(entrada) <= len(opcoes):
            return opcoes[int(entrada) - 1]
        print("Opção inválida. Tente novamente.")


def _consultar_resultados():
    """Exibe histórico de execuções, falhas registradas e avaliações humanas."""
    print("\n--- Histórico de Execuções e Avaliações ---")
    pasta_resultados = Path("results")
    pasta_avaliacoes = Path("evaluations")

    # --- Resumo do registro de lote (inclui ERROR/FAILED) ---
    arquivo_registro = pasta_resultados / "registro_lote.json"
    if arquivo_registro.exists():
        try:
            from app.experiment.batch_registry import RegistroLote
            reg = RegistroLote(arquivo=str(arquivo_registro))
            print(f"\n{reg.resumo()}")
            exps = reg._estado.get("experimentos", {})
            falhas = {k: v for k, v in exps.items() if v.get("status") in ("ERROR", "FAILED")}
            if falhas:
                print("\nExperimentos com falha registrada:")
                for chave, entrada in sorted(falhas.items()):
                    tentativas_ant = len(entrada.get("historico_tentativas", []))
                    hist_str = f" | {tentativas_ant} tentativa(s) anterior(es)" if tentativas_ant else ""
                    print(
                        f"  [{entrada.get('status')}] "
                        f"{entrada.get('task_id')} | {entrada.get('modelo')} | "
                        f"{entrada.get('estrategia')} | Rep {entrada.get('repeticao')}"
                        f"{hist_str}"
                    )
                    motivo = entrada.get("motivo_falha")
                    if motivo:
                        resumo_motivo = motivo[:120] + "..." if len(motivo) > 120 else motivo
                        print(f"    Motivo: {resumo_motivo}")
        except Exception as e:
            print(f"  (Erro ao ler registro de lote: {e})")

    # --- Arquivos de resultado individuais ---
    jsons = list(pasta_resultados.glob("resultado_*.json")) if pasta_resultados.exists() else []
    if not jsons:
        print("\nNenhum arquivo de resultado encontrado em 'results/'.")
        print("-------------------------------------------")
        return

    avaliacoes_dict = {}
    if pasta_avaliacoes.exists():
        for arq_av in pasta_avaliacoes.glob("avaliacao_*.json"):
            try:
                with arq_av.open(encoding="utf-8") as f:
                    av_data = json.load(f)
                if "experiment_id" in av_data:
                    avaliacoes_dict[av_data["experiment_id"]] = av_data
            except Exception as e:
                print(f"Erro ao ler avaliação {arq_av.name}: {e}")

    print(f"\nResultados individuais ({len(jsons)} arquivo(s)):")
    for arq_res in sorted(jsons, key=lambda x: x.stat().st_mtime):
        try:
            with arq_res.open(encoding="utf-8") as f:
                res = json.load(f)
            exp_id = res.get("experiment_id", "Desconhecido")
            task = res.get("task_id", "N/A")
            model = res.get("model", "N/A")
            status = res.get("status", "N/A")
            rep = res.get("repetition")
            rep_str = f" | Rep {rep}" if rep else ""
            print(f"\nID: {exp_id} | Tarefa: {task} | Modelo: {model}{rep_str} | Status: {status}")
            if status == "SUCCESS":
                av = avaliacoes_dict.get(exp_id)
                if av:
                    print(
                        f"  └─ Avaliação: Média {av.get('media')} "
                        f"(Regras: {av.get('regras_negocio')}, "
                        f"Cenários: {av.get('cenarios')}, "
                        f"Correção: {av.get('correcao')}, "
                        f"Eficácia: {av.get('execucao_eficacia')})"
                    )
                else:
                    print("  └─ Avaliação: Pendente")
            else:
                print(f"  └─ Motivo da falha: {res.get('error_message', 'Sem detalhes')}")
        except Exception as e:
            print(f"Erro ao ler resultado {arq_res.name}: {e}")

    print("\n-------------------------------------------")


def _ler_nota(mensagem: str) -> float:
    while True:
        try:
            nota = float(input(mensagem))
            if 0 <= nota <= 5:
                return nota
            print("    Erro: A nota deve estar entre 0 e 5.")
        except ValueError:
            print("    Erro: Digite um número válido (ex: 4 ou 4.5).")


def _registrar_avaliacao(exp_id: str):
    from app.evaluation.results import salvar_avaliacao_json
    print(f"\n  Avaliação humana para experimento {exp_id}:")
    rn = _ler_nota("    1. Regras de negócio (0-5): ")
    cen = _ler_nota("    2. Cenários (0-5): ")
    cor = _ler_nota("    3. Correção (0-5): ")
    ef = _ler_nota("    4. Eficácia na execução (0-5): ")
    avaliacao = {
        "experiment_id": exp_id,
        "regras_negocio": rn,
        "cenarios": cen,
        "correcao": cor,
        "execucao_eficacia": ef,
    }
    caminho = salvar_avaliacao_json(avaliacao)
    print(f"  ✓  Avaliação registrada em {caminho}")


def _executar_experimento():
    from app.config import ESFORCO, MODELOS, NUM_REPETICOES, obter_chave_api
    from app.experiment.batch_registry import RegistroLote
    from app.experiment.budget import ControladorOrcamentoGlobal, OrcamentoGlobalExcedido
    from app.experiment.rate_limiter import (
        GeminiRateLimiter,
        QuotaDiariaEsgotada,
        RateLimitExcedido,
        criar_rate_limiter_gemini,
    )
    from app.experiment.runner import BudgetExceedido, executar_experimento
    from app.llm import criar_cliente
    from app.tasks.task_loader import load_tasks

    piloto_str = _selecionar_opcao(
        ["sim", "nao"], "Marcar como execução piloto (separada dos resultados oficiais)?"
    )
    is_pilot = piloto_str == "sim"

    print("\nCarregando tarefas...")
    try:
        tasks_todas = load_tasks()
    except Exception as exc:
        print(f"Erro ao carregar tarefas: {exc}")
        return
    print(f"{len(tasks_todas)} tarefa(s) carregada(s).")

    # --- Filtros de execução ---
    # Provedor
    provedores_disponiveis = list(MODELOS.keys())  # ["anthropic", "gemini"]
    opcoes_prov = provedores_disponiveis + ["ambos"]
    prov_sel = _selecionar_opcao(opcoes_prov, "Qual provedor executar?")
    if prov_sel == "ambos":
        modelos_sel = dict(MODELOS)
    else:
        modelos_sel = {prov_sel: MODELOS[prov_sel]}

    # Estratégia
    est_sel = _selecionar_opcao(
        ["single-shot", "agentic", "ambas"], "Qual estratégia executar?"
    )
    estrategias = ["single-shot", "agentic"] if est_sel == "ambas" else [est_sel]

    # Tarefa
    task_ids = [t["id"] for t in tasks_todas]
    opcoes_task = task_ids + ["todas"]
    task_sel = _selecionar_opcao(opcoes_task, "Qual tarefa executar?")
    tasks = tasks_todas if task_sel == "todas" else [t for t in tasks_todas if t["id"] == task_sel]

    total = len(modelos_sel) * len(estrategias) * len(tasks) * NUM_REPETICOES

    # Orçamento global — solicitar teto ao usuário
    if not is_pilot:
        print(f"\nTotal de execuções planejadas: {total}")
        print("Configure o teto global de orçamento (USD) para o lote.")
        print("  Digite um valor (ex: 10.00) ou pressione Enter para continuar sem teto global.")
        teto_str = input("  Teto global (USD): ").strip()
        if teto_str:
            try:
                teto_global = Decimal(teto_str)
            except Exception:
                print("  Valor inválido. Continuando sem teto global.")
                teto_global = None
        else:
            teto_global = None
    else:
        teto_global = None

    pasta_resultados = "results/piloto" if is_pilot else "results"
    arquivo_orcamento = f"{pasta_resultados}/orcamento_global.json"
    arquivo_registro = f"{pasta_resultados}/registro_lote.json"

    orcamento = ControladorOrcamentoGlobal(
        limite_usd=teto_global, arquivo_estado=arquivo_orcamento
    )
    registro = RegistroLote(arquivo=arquivo_registro)
    rate_limiter = criar_rate_limiter_gemini()

    print(f"\n{orcamento.resumo()}")
    print(rate_limiter.status())

    # Opção de retentar falhas — somente para lote oficial com erros registrados
    retentar_erros = False
    if not is_pilot and registro.tem_erros():
        print("\n  ⚠  Há experimentos com falha registrada (ERROR/FAILED).")
        print("  Por padrão, falhas anteriores são puladas para não contaminar as três")
        print("  repetições planejadas. Uma nova tentativa preserva o histórico anterior.")
        ret_str = _selecionar_opcao(
            ["nao", "sim"],
            "Retentar experimentos com falha registrada nesta execução?"
        )
        retentar_erros = ret_str == "sim"

    print(
        f"\nSerão realizadas {total} execuções "
        f"({NUM_REPETICOES} repetições × {len(tasks)} tarefa(s) × "
        f"{len(estrategias)} estratégia(s) × {len(modelos_sel)} provedor(es))."
    )

    clientes: dict = {}
    erros_cliente: dict = {}
    for provedor, model in modelos_sel.items():
        try:
            api_key = obter_chave_api(provedor)
            clientes[model] = criar_cliente(provedor, api_key, model, effort=ESFORCO)
        except Exception as exc:
            erros_cliente[model] = str(exc)
            print(f"  ⚠  {model}: {exc}")

    realizadas = 0
    puladas = 0
    for model in modelos_sel.values():
        for estrategia in estrategias:
            for task in tasks:
                for repeticao in range(1, NUM_REPETICOES + 1):
                    realizadas += 1
                    task_id = task["id"]
                    prefixo = "[PILOTO] " if is_pilot else ""
                    print(
                        f"\n{prefixo}[{realizadas}/{total}] "
                        f"{task_id} | {model} | {estrategia} | repetição {repeticao}"
                    )

                    # Verificar se deve pular (apenas lote oficial)
                    if not is_pilot and registro.deve_pular(model, estrategia, task_id, repeticao, retentar_erros):
                        status_reg = registro.status_combinacao(model, estrategia, task_id, repeticao)
                        if status_reg == "SUCCESS":
                            print("  ↩  Já concluído (SUCCESS) — pulando.")
                        else:
                            print(f"  ⚠  Falha anterior ({status_reg}) — pulando (use 'retentar' para tentar novamente).")
                        puladas += 1
                        continue

                    # Verificar orçamento global preventivamente
                    try:
                        orcamento.verificar_antes_de_iniciar()
                    except OrcamentoGlobalExcedido as exc:
                        print(f"  ✗  {exc}")
                        print("  Lote interrompido por orçamento global. Resultados anteriores preservados.")
                        return

                    # Verificação de quota diária (RPD) antes de iniciar o experimento.
                    # O rate_limiter também é passado ao executar_experimento para
                    # controle por chamada (inclusive iterações agentic).
                    if "gemini" in model.lower():
                        try:
                            rate_limiter.antes_da_chamada()
                        except QuotaDiariaEsgotada as exc:
                            print(f"  ✗  {exc}")
                            return

                    erro = erros_cliente.get(model)
                    if erro:

                        class _ClienteIndisponivel:
                            def generate(self, *a, **kw):
                                raise RuntimeError(erro)

                        client = _ClienteIndisponivel()
                    else:
                        client = clientes[model]

                    custo_experimento: Decimal | None = None
                    try:
                        resultado = executar_experimento(
                            task=task,
                            client=client,
                            model=model,
                            strategy_name=estrategia,
                            effort=ESFORCO,
                            repetition=repeticao,
                            is_pilot=is_pilot,
                            complexity=task.get("complexity"),
                            rate_limiter=rate_limiter if "gemini" in model.lower() else None,
                            orcamento_global=orcamento,
                        )
                        custo_experimento = Decimal(resultado.get("estimated_cost") or "0")
                        exec_ok = resultado.get("execution_result") or {}
                        status_icon = "✓" if exec_ok.get("success", True) else "⚠"
                        print(
                            f"  {status_icon}  tokens={resultado['total_tokens']} | "
                            f"custo=${resultado['estimated_cost']} USD | "
                            f"duração={resultado['duration_seconds']:.2f}s | "
                            f"stop={resultado.get('stop_reason', 'n/a')}"
                        )

                        # Registrar no orçamento global
                        orcamento.registrar_experimento(
                            experiment_id=resultado.get("experiment_id", ""),
                            custo_usd=custo_experimento,
                            modelo=model, estrategia=estrategia,
                            task_id=task_id, repeticao=repeticao,
                            status="SUCCESS",
                        )

                        # Registrar no registro de lote
                        if not is_pilot:
                            registro.registrar(
                                model, estrategia, task_id, repeticao,
                                status="SUCCESS",
                                experiment_id=resultado.get("experiment_id"),
                            )

                        exp_id = resultado.get("experiment_id")
                        if exp_id and exec_ok.get("success"):
                            deseja = input("  Registrar avaliação humana? (s/n): ").strip().lower()
                            if deseja == "s":
                                _registrar_avaliacao(exp_id)

                    except RateLimitExcedido as exc:
                        print(f"  ✗  {exc}")
                        if "gemini" in model.lower():
                            rate_limiter.apos_erro_timeout()
                        if not is_pilot:
                            registro.registrar(
                                model, estrategia, task_id, repeticao,
                                status="FAILED", motivo_falha=str(exc)
                            )
                        orcamento.registrar_experimento(
                            "", custo_usd=None, modelo=model, estrategia=estrategia,
                            task_id=task_id, repeticao=repeticao, status="FAILED",
                            motivo_interrupcao=str(exc),
                        )
                        print("  Interrompendo lote por rate limit 429.")
                        return

                    except QuotaDiariaEsgotada as exc:
                        print(f"  ✗  {exc}")
                        return

                    except BudgetExceedido as exc:
                        print(f"  ✗  Orçamento individual excedido: {exc}")
                        if not is_pilot:
                            registro.registrar(
                                model, estrategia, task_id, repeticao,
                                status="FAILED", motivo_falha=str(exc)
                            )

                    except RuntimeError as exc:
                        msg = str(exc)
                        # Timeout sem resposta → custo desconhecido
                        custo_registro = None if ("Timeout" in msg or "ReadTimeout" in msg) else Decimal("0")
                        print(f"  ✗  Erro: {msg}")
                        if "gemini" in model.lower() and "Timeout" in msg:
                            rate_limiter.apos_erro_timeout()
                        orcamento.registrar_experimento(
                            "", custo_usd=custo_registro, modelo=model, estrategia=estrategia,
                            task_id=task_id, repeticao=repeticao, status="ERROR",
                            motivo_interrupcao=msg,
                        )
                        if not is_pilot:
                            registro.registrar(
                                model, estrategia, task_id, repeticao,
                                status="ERROR", motivo_falha=msg
                            )

                    except Exception as exc:
                        print(f"  ✗  Erro inesperado: {exc}")
                        if not is_pilot:
                            registro.registrar(
                                model, estrategia, task_id, repeticao,
                                status="ERROR", motivo_falha=str(exc)
                            )

    print(f"\nLote concluído. {realizadas - puladas} executadas, {puladas} puladas.")
    print(orcamento.resumo())
    print(f"Resultados salvos em {pasta_resultados}/")


def main():
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass  # python-dotenv opcional; variáveis podem vir do ambiente do SO

    while True:
        exibir_menu()
        opcao = input("Escolha uma opção: ").strip()

        if opcao == "1":
            _executar_experimento()

        elif opcao == "2":
            _consultar_resultados()

        elif opcao == "0":
            print("\nEncerrando a aplicação.")
            break

        else:
            print("\nOpção inválida. Tente novamente.")


if __name__ == "__main__":
    main()
