# Análise Comparativa de LLM Single-Shot e Agentes LLM na Geração de Testes de Software

> Repositório oficial do Trabalho de Conclusão de Curso (TCC) apresentado ao **Inatel** (Instituto Nacional de Telecomunicações) como parte dos requisitos para obtenção do grau de Bacharel em Engenharia da Computação e Software.

---

## 👥 Autoras 

* Ana Júlia Pinto
* Jéssica Guerzoni Figueiredo Silva
* Sabrina Ramos Silveira

## 👥Orientador
* **Orientador:** Prof. Me. Christopher de Souza Lima Francisco

---

## 🎯 Sobre o Projeto

A realização dos testes de software é essencial para garantir a qualidade e a confiabilidade de sistemas de software, mas sua elaboração e execução demandam bastante tempo dos profissionais de Quality Assurance (QA). Com o avanço dos **Large Language Models (LLMs)**, surgiram novas formas de automatizar essa etapa:

1. **Abordagem Single-Shot:** O modelo recebe as instruções necessárias e gera os testes em uma única interação.  
2. **Abordagem baseada em Agentes LLM:** O sistema realiza múltiplas etapas iterativas, utilizando ferramentas para executar os testes gerados, analisar resultados e refinar a solução.

Este trabalho propõe uma **comparação experimental** entre essas duas abordagens considerando diferentes níveis de complexidade de tarefas. O objetivo não é determinar uma solução universalmente superior, mas identificar em quais cenários o custo adicional de um agente se justifica frente à simplicidade do *single-shot*.

---

## 📊 Métricas:

O estudo analisa o comportamento de ambas as abordagens com base em:

* **Eficácia:** Capacidade de cobrir cenários e regras de negócio.
* **Qualidade do Código:** Boa estrutura dos testes gerados.
* **Desempenho:** Tempo de execução total.
* **Custo:** Consumo de recursos e tokens nas chamadas ao modelo.

---

## ⚙️ Configuração e execução

### 1. Instalar dependências

```bash
pip install -r requirements.txt
```

### 2. Configurar variáveis de ambiente

```bash
cp .env.example .env
# Edite .env e preencha ANTHROPIC_API_KEY e/ou GEMINI_API_KEY
```

### 3. Executar os testes automatizados

```bash
python -m pytest -q
```

Todos os testes rodam sem chamadas reais à API. A saída esperada é `XX passed`.

### 4. Iniciar o programa

```bash
python -m app.main
```

O menu interativo permite:
- **Opção 1** — selecionar provedor (Anthropic/Gemini), estratégia (single-shot/agentic) e executar o experimento em todas as tarefas de `experiments/tasks.json`. Resultados são salvos em `results/` como arquivos JSON individuais.
- **Opção 2** — consulta de resultados (placeholder).

---

## 📁 Estrutura relevante

```
app/
  config.py            # IDs de modelo, preços e parâmetros centralizados
  llm/__init__.py      # Adaptadores AnthropicClient e GeminiClient
  executor/            # Executor de testes via subprocesso
  experiment/runner.py # Orquestrador: estratégia → métricas → persistência
  strategies/          # SingleShotStrategy e AgenticStrategy
  evaluation/          # metrics.py e results.py
  tasks/task_loader.py # Carrega experiments/tasks.json
experiments/tasks.json # Tarefas do experimento
results/               # JSONs gerados (criado automaticamente)
tests/                 # Testes unitários (sem chamadas reais)
```

---

## 🔑 Chaves de API

As chaves nunca são incluídas no código ou nos resultados. Configure-as exclusivamente via variáveis de ambiente. Consulte a configuração de preços em `app/config.py` — os valores são referências documentadas (out/2025) e devem ser confirmados antes de interpretar resultados de custo.
