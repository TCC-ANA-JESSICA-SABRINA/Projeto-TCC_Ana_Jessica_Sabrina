import json
from pathlib import Path
from app.evaluation.results import salvar_resultado_json, salvar_avaliacao_json
import traceback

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
    print("\n--- Histórico de Execuções e Avaliações ---")
    pasta_resultados = Path("results")
    pasta_avaliacoes = Path("evaluations")
    
    if not pasta_resultados.exists() or not list(pasta_resultados.glob("*.json")):
        print("Nenhum resultado encontrado na pasta 'results/'. Execute um experimento primeiro.")
        return
        
    # 1. Carregar todas as avaliações num dicionário usando o experiment_id como chave
    avaliacoes_dict = {}
    if pasta_avaliacoes.exists():
        for arq_av in pasta_avaliacoes.glob("*.json"):
            try:
                with open(arq_av, "r", encoding="utf-8") as f:
                    av_data = json.load(f)
                    if "experiment_id" in av_data:
                        avaliacoes_dict[av_data["experiment_id"]] = av_data
            except Exception as e:
                print(f"Erro ao ler avaliação {arq_av.name}: {e}")

    # 2. Ler e listar os resultados, cruzando com as avaliações
    for arq_res in sorted(pasta_resultados.glob("*.json"), key=lambda x: x.stat().st_mtime):
        try:
            with open(arq_res, "r", encoding="utf-8") as f:
                res = json.load(f)
                
                exp_id = res.get("experiment_id", "Desconhecido")
                task = res.get("task_id", "N/A")
                model = res.get("model", "N/A")
                status = res.get("status", "N/A")
                
                print(f"\nID: {exp_id} | Tarefa: {task} | Modelo: {model} | Status: {status}")
                
                if status == "SUCCESS":
                    av = avaliacoes_dict.get(exp_id)
                    if av:
                        print(f"  └─ Avaliação: Média {av.get('media')} (Regras: {av.get('regras_negocio')}, Cenários: {av.get('cenarios')}, Correção: {av.get('correcao')}, Eficácia: {av.get('execucao_eficacia')})")
                    else:
                        print("  └─ Avaliação: Pendente (Nenhuma nota registrada)")
                else:
                    print(f"  └─ Motivo da falha: {res.get('error_message', 'Sem detalhes')}")
                    
        except Exception as e:
            print(f"Erro ao ler resultado {arq_res.name}: {e}")
            
    print("\n-------------------------------------------")


def _executar_experimento():
    from app.config import MODELOS, obter_chave_api
    from app.experiment.runner import executar_experimento
    from app.llm import criar_cliente
    from app.tasks.task_loader import load_tasks

    provedor = _selecionar_opcao(
        list(MODELOS.keys()), "Provedores disponíveis"
    )
    model = MODELOS[provedor]
    print(f"  Modelo selecionado: {model}")

    estrategia = _selecionar_opcao(
        ["single-shot", "agentic"], "Estratégias disponíveis"
    )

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
        client = criar_cliente(provedor, api_key, model)
    except ImportError as exc:
        print(f"\nDependência não instalada: {exc}")
        return

    print(f"\nExecutando {estrategia} com {model}...")
    for task in tasks:
        print(f"\n  [{task['id']}] {task['title']}")
        status = "SUCCESS"
        error_msg = None
        resultado = None

        try:
            resultado = executar_experimento(task, client, model, estrategia)
            resultado["status"] = "SUCCESS"
            resultado["error_message"] = None
            print(
                f"  ✓  tokens={resultado.get('total_tokens', 0)} | "
                f"custo={resultado.get('estimated_cost', 0)} USD | "
                f"duração={resultado.get('duration_seconds', 0):.2f}s"
            )
        except TimeoutError:
            status = "TIMEOUT"
            error_msg = "A execução excedeu o tempo limite."
            print(f"  ✗  {status}: {error_msg}")
        except Exception as exc:
            msg_erro = str(exc).lower()
            if any(termo in msg_erro for termo in ["api", "token", "model", "llm", "connection", "rate limit"]):
                status = "LLM_ERROR"
            else:
                status = "EXECUTION_ERROR"
            
            error_msg = str(exc)
            print(f"  ✗  {status}: {error_msg}")

        if not resultado:
            from uuid import uuid4
            resultado = {
                "experiment_id": f"ERR_{uuid4().hex[:8]}",
                "task_id": task['id'],
                "model": model,
                "strategy": estrategia,
                "duration_seconds": None,
                "input_tokens": None,
                "output_tokens": None,
                "total_tokens": None,
                "estimated_cost": None,
                "generated_tests": None,
                "status": status,
                "error_message": error_msg
            }
        else:
            resultado["status"] = status
            resultado["error_message"] = error_msg

        try:
            salvar_resultado_json(resultado)
        except Exception as save_err:
            print(f"  ✗ Erro crítico ao salvar JSON de resultado: {save_err}")

        # --- AVALIAÇÃO HUMANA (Apenas se não houve erro) ---
        if status == "SUCCESS":
            exp_id = resultado.get("experiment_id")
            if exp_id:
                deseja_avaliar = input("  Deseja registrar avaliação humana? (s/n): ").strip().lower()
                if deseja_avaliar == 's':
                    # Função auxiliar para garantir que a nota é válida e não quebra o script
                    def ler_nota(mensagem):
                        while True:
                            try:
                                nota = float(input(mensagem))
                                if 0 <= nota <= 5:
                                    return nota
                                print("    Erro: A nota deve estar entre 0 e 5.")
                            except ValueError:
                                print("    Erro: Digite um número válido (ex: 4 ou 4.5).")

                    # Coleta segura das notas
                    rn = ler_nota("    1. Regras de negócio (0-5): ")
                    cen = ler_nota("    2. Cenários (0-5): ")
                    corr = ler_nota("    3. Correção (0-5): ")
                    efic = ler_nota("    4. Eficácia (0-5): ")
                    
                    avaliacao_data = {
                        "experiment_id": exp_id,
                        "regras_negocio": rn,
                        "cenarios": cen,
                        "correcao": corr,
                        "execucao_eficacia": efic
                    }
                    try:
                        salvar_avaliacao_json(avaliacao_data)
                        print("  ✓ Avaliação salva com sucesso.")
                    except Exception as e:
                        print(f"  ✗ Erro ao salvar avaliação: {e}")

    print("\nExperimento concluído. Resultados salvos em results/.")


def main():
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass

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