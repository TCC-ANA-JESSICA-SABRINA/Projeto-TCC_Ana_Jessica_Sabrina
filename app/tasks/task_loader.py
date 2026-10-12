import json
from pathlib import Path

def load_tasks() -> list:
    """
    Lê e valida as tarefas cadastradas em experiments/tasks.json a partir da raiz do projeto.
    Retorna uma lista de dicionários com as tarefas se tudo estiver correto.
    Lança excepções claras em caso de falha de leitura, JSON malformado ou estrutura incorreta.
    """
    #Liga a raiz do projeto a partir do ficheiro (app/tasks/task_loader.py)
    project_root = Path(__file__).resolve().parent.parent.parent
    tasks_path = project_root / "experiments" / "tasks.json"

    # 1 e 2. Verificar a existencia do arquivo
    if not tasks_path.exists():
        raise FileNotFoundError(
            f"Erro crítico: O ficheiro de tarefas não foi encontrado no caminho esperado: {tasks_path}"
        )

    # 3. Interpretação do conteúdo JSON
    try:
        with open(tasks_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        raise ValueError(
            f"Erro de sintaxe JSON: O ficheiro '{tasks_path}' contém um formato inválido. Detalhe: {e}"
        )

    # 4 e 6. Verificar se o conteúdo possui uma lista de tarefas e não está vazio/malformado
    if not isinstance(data, list):
        raise TypeError(
            f"Estrutura inválida: O conteúdo de '{tasks_path}' deve ser uma lista JSON de tarefas, "
            f"mas foi encontrado o tipo '{type(data).__name__}'."
        )

    if len(data) == 0:
        raise ValueError(
            f"Aviso: O ficheiro '{tasks_path}' está vazio ou não contém nenhuma tarefa registada."
        )

    # 5. Retornar a lista de tarefas válida
    return data


if __name__ == "__main__":
    # Execução simples para testar o carregamento diretamente no terminal
    try:
        tasks = load_tasks()
        print(f"[SUCESSO] Foram carregadas {len(tasks)} tarefas com sucesso a partir de experiments/tasks.json!")
        for task in tasks:
            print(f" -> ID: {task.get('id')} | Título: {task.get('title')} | Complexidade: {task.get('complexity')}")
    except Exception as e:
        print(f"[ERRO] {e}")