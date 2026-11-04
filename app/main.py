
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
    from app.config import MODELOS, NUM_REPETICOES, obter_chave_api
    from app.experiment.runner import executar_experimento
    from app.llm import criar_cliente
    from app.tasks.task_loader import load_tasks

    estrategias = ["single-shot", "agentic"]

    print("\nCarregando tarefas...")
    try:
        tasks = load_tasks()
    except Exception as exc:
        print(f"Erro ao carregar tarefas: {exc}")
        return
    print(f"{len(tasks)} tarefa(s) carregada(s).")

    total = len(MODELOS) * len(estrategias) * len(tasks) * NUM_REPETICOES
    print(f"\nSerão realizadas {total} tentativas ({NUM_REPETICOES} repetições por combinação).")
    clientes = {}
    erros_cliente = {}
    for provedor, model in MODELOS.items():
        try:
            clientes[model] = criar_cliente(provedor, obter_chave_api(provedor), model)
        except Exception as exc:
            erros_cliente[model] = str(exc)

    realizadas = 0
    for model in MODELOS.values():
        for estrategia in estrategias:
            for task in tasks:
                for repeticao in range(1, NUM_REPETICOES + 1):
                    realizadas += 1
                    erro = erros_cliente.get(model)
                    if erro:
                        class ClienteIndisponivel:
                            def generate(self, *args, **kwargs):
                                raise RuntimeError(erro)
                        client = ClienteIndisponivel()
                    else:
                        client = clientes[model]
                    resultado = executar_experimento(
                        task, client, model, estrategia, repetition=repeticao,
                    )
                    print(
                        f"[{realizadas}/{total}] {task['id']} | {model} | {estrategia} | "
                        f"repetição {repeticao}: {resultado['status']}"
                    )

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
