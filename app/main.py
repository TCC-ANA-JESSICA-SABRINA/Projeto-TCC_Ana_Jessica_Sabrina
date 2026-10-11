
def exibir_menu():
    print("\n=== TCC: Comparação entre LLMs ===")
    print("1. Executar experimento")
    print("2. Consultar resultados")
    print("0. Sair")


def main():
    while True:
        exibir_menu()
        opcao = input("Escolha uma opção: ").strip()

        if opcao == "1":
            print("\nA execução dos experimentos será implementada aqui.")

        elif opcao == "2":
            print("\nA consulta dos resultados será implementada aqui.")

        elif opcao == "0":
            print("\nEncerrando a aplicação.")
            break

        else:
            print("\nOpção inválida. Tente novamente.")


if __name__ == "__main__":
    main()