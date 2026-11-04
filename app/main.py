import json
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
    """Exibe histórico de execuções e avaliações humanas registradas."""
    print("\n--- Histórico de Execuções e Avaliações ---")
    pasta_resultados = Path("results")
    pasta_avaliacoes = Path("evaluations")

    jsons = list(pasta_resultados.glob("resultado_*.json")) if pasta_resultados.exists() else []
    if not jsons:
        print("Nenhum resultado encontrado em 'results/'. Execute um experimento primeiro.")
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
    from app.experiment.runner import executar_experimento
    from app.llm import criar_cliente
    from app.tasks.task_loader import load_tasks

    piloto_str = _selecionar_opcao(
        ["sim", "nao"], "Marcar como execução piloto (separada dos resultados oficiais)?"
    )
    is_pilot = piloto_str == "sim"

    print("\nCarregando tarefas...")
    try:
        tasks = load_tasks()
    except Exception as exc:
        print(f"Erro ao carregar tarefas: {exc}")
        return
    print(f"{len(tasks)} tarefa(s) carregada(s).")

    estrategias = ["single-shot", "agentic"]
    total = len(MODELOS) * len(estrategias) * len(tasks) * NUM_REPETICOES
    print(
        f"\nSerão realizadas {total} execuções "
        f"({NUM_REPETICOES} repetições × {len(tasks)} tarefas × "
        f"{len(estrategias)} estratégias × {len(MODELOS)} modelos)."
    )

    clientes: dict = {}
    erros_cliente: dict = {}
    for provedor, model in MODELOS.items():
        try:
            api_key = obter_chave_api(provedor)
            clientes[model] = criar_cliente(provedor, api_key, model, effort=ESFORCO)
        except Exception as exc:
            erros_cliente[model] = str(exc)
            print(f"  ⚠  {model}: {exc}")

    realizadas = 0
    for model in MODELOS.values():
        for estrategia in estrategias:
            for task in tasks:
                for repeticao in range(1, NUM_REPETICOES + 1):
                    realizadas += 1
                    prefixo = "[PILOTO] " if is_pilot else ""
                    print(
                        f"\n{prefixo}[{realizadas}/{total}] "
                        f"{task['id']} | {model} | {estrategia} | repetição {repeticao}"
                    )
                    erro = erros_cliente.get(model)
                    if erro:

                        class _ClienteIndisponivel:
                            def generate(self, *args, **kwargs):
                                raise RuntimeError(erro)

                        client = _ClienteIndisponivel()
                    else:
                        client = clientes[model]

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
                        )
                        exec_ok = resultado.get("execution_result") or {}
                        status_icon = "✓" if exec_ok.get("success", True) else "⚠"
                        print(
                            f"  {status_icon}  tokens={resultado['total_tokens']} | "
                            f"custo={resultado['estimated_cost']} USD | "
                            f"duração={resultado['duration_seconds']:.2f}s | "
                            f"stop={resultado.get('stop_reason', 'n/a')}"
                        )
                        exp_id = resultado.get("experiment_id")
                        if exp_id and exec_ok.get("success"):
                            deseja = input("  Registrar avaliação humana? (s/n): ").strip().lower()
                            if deseja == "s":
                                _registrar_avaliacao(exp_id)
                    except Exception as exc:
                        print(f"  ✗  Erro: {exc}")

    print("\nExperimento concluído. Resultados salvos em results/")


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
