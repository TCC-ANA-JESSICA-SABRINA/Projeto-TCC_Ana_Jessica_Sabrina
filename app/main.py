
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


def _executar_experimento():
    from app.config import ESFORCO, MODELOS, obter_chave_api
    from app.experiment.runner import executar_experimento
    from app.llm import criar_cliente
    from app.tasks.task_loader import load_tasks

    provedor = _selecionar_opcao(
        list(MODELOS.keys()), "Provedores disponíveis"
    )
    model = MODELOS[provedor]
    print(f"  Modelo selecionado: {model}")
    print(f"  Esforço configurado: {ESFORCO}")

    estrategia = _selecionar_opcao(
        ["single-shot", "agentic"], "Estratégias disponíveis"
    )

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

    try:
        api_key = obter_chave_api(provedor)
    except RuntimeError as exc:
        print(f"\nConfiguração ausente: {exc}")
        return

    try:
        client = criar_cliente(provedor, api_key, model, effort=ESFORCO)
    except ImportError as exc:
        print(f"\nDependência não instalada: {exc}")
        return

    prefixo = "[PILOTO] " if is_pilot else ""
    print(f"\n{prefixo}Executando {estrategia} com {model} (esforço={ESFORCO})...")
    for task in tasks:
        print(f"\n  [{task['id']}] {task['title']}")
        try:
            resultado = executar_experimento(
                task=task,
                client=client,
                model=model,
                strategy_name=estrategia,
                effort=ESFORCO,
                is_pilot=is_pilot,
            )
            status = "✓"
            exec_ok = resultado.get("execution_result", {}) or {}
            if not exec_ok.get("success", True):
                status = "⚠"
            print(
                f"  {status}  tokens={resultado['total_tokens']} | "
                f"custo={resultado['estimated_cost']} USD | "
                f"duração={resultado['duration_seconds']:.2f}s | "
                f"iterações={resultado.get('num_iterations', 1)} | "
                f"stop={resultado.get('stop_reason', 'n/a')}"
            )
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
            print("\nA consulta dos resultados será implementada aqui.")

        elif opcao == "0":
            print("\nEncerrando a aplicação.")
            break

        else:
            print("\nOpção inválida. Tente novamente.")


if __name__ == "__main__":
    main()
