# Análise Comparativa de LLMs Single-Shot e Agentes LLM na Geração de Testes de Software

> Repositório do Trabalho de Conclusão de Curso (TCC) apresentado ao **Inatel — Instituto Nacional de Telecomunicações**, como parte dos requisitos para obtenção do grau de Bacharel em Engenharia da Computação e Software.

## Autoras

- Ana Júlia Pinto
- Jéssica Guerzoni Figueiredo Silva
- Sabrina Ramos Silveira

## Orientador

Prof. Me. Christopher de Souza Lima Francisco

## Sobre o projeto

Este projeto realiza um estudo comparativo de duas estratégias que utilizam **Large Language Models (LLMs)** para gerar testes automatizados de software:

- **Single-shot:** o modelo recebe a documentação e a descrição da tarefa e gera os testes em uma única chamada. Os testes são executados depois, sem que o resultado retorne ao modelo para revisão.
- **Agentic:** o modelo gera testes que são executados; quando há falhas, o resultado da execução é enviado como feedback para uma nova tentativa de geração e aprimoramento.

O objetivo é investigar em quais tarefas e níveis de complexidade a estratégia agentic pode trazer ganhos que justifiquem o maior consumo de tokens, tempo e custo. O sistema **JAVAL** é utilizado como sistema externo sob teste; este repositório contém o ambiente experimental que prepara as tarefas, consulta os modelos, executa os testes e registra os resultados.

## Desenho experimental

As tarefas experimentais são cadastradas em [`experiments/tasks.json`](experiments/tasks.json). Cada tarefa contém a descrição e as informações necessárias para orientar a geração dos testes. O ambiente também fornece aos modelos a documentação técnica e funcional do JAVAL mantida em `app/context/docs/`.

O programa permite selecionar o provedor, a estratégia e uma tarefa específica ou todas as tarefas cadastradas. O número planejado de execuções é calculado a partir das combinações selecionadas de modelos, estratégias e tarefas, multiplicadas pelo número de repetições definido em `app/config.py`. Portanto, esse total pode mudar conforme o conteúdo de `experiments/tasks.json` e as seleções feitas ao iniciar o experimento.

No artigo, o planejamento experimental descrito considera três tarefas, dois modelos, duas estratégias e três repetições independentes, totalizando **36 execuções planejadas**. Esse número corresponde ao desenho do estudo; não é um total fixo imposto pelo programa.

A estratégia agentic tem limite configurado de três iterações por experimento. As execuções usam as configurações de modelo e esforço definidas em `app/config.py`.

## Avaliação

O ambiente registra métricas quantitativas para análise comparativa:

- quantidade de testes aprovados, reprovados e com erros, quando extraível do resultado do Pytest;
- duração total do experimento e duração da execução dos testes;
- tokens de entrada e saída;
- custo estimado das chamadas ao modelo;
- quantidade de chamadas e iterações, além do motivo de encerramento.

A avaliação qualitativa é feita por avaliadores humanos, com notas de 0 a 5 para cobertura das regras de negócio, cobertura de cenários, correção dos testes e eficácia da execução. O programa calcula a média dos quatro critérios e associa a avaliação ao experimento correspondente.

Falhas de testes, erros de execução e falhas de infraestrutura devem ser analisados separadamente. Uma execução concluída pelo ambiente não significa, por si só, que todos os testes gerados passaram.

## Requisitos e configuração

Requer Python e acesso às APIs dos provedores escolhidos. Para instalar as dependências:

```bash
pip install -r requirements.txt
```

Copie `.env.example` para `.env` e preencha a chave do provedor que será usado:

```text
ANTHROPIC_API_KEY=
GEMINI_API_KEY=
```

Mantenha o arquivo `.env` local e não compartilhe nem versione chaves de API. Os scripts de piloto também requerem as credenciais de acesso ao JAVAL (`JAVAL_EMAIL` e `JAVAL_PASSWORD`). `JAVAL_BASE_URL` é opcional e, quando omitido, usa `http://localhost:8080`.

Os modelos, preços de referência, número de repetições, limite de iterações, limites de consumo e demais parâmetros do experimento estão centralizados em `app/config.py`. Confira as informações de preço e os limites aplicáveis à sua conta antes de interpretar custos ou iniciar lotes.

## Como executar

### Aplicação interativa

```bash
python -m app.main
```

No menu, é possível iniciar um experimento e escolher provedor, estratégia e tarefa. Também é possível consultar o histórico dos resultados e registrar avaliações humanas. Os lotes oficiais mantêm um registro de combinações executadas para evitar repetir execuções já concluídas; pilotos são mantidos separadamente.

### Pilotos

Há scripts para execuções piloto individuais:

```bash
python pilot_run.py
python pilot_gemini_singleshot.py
python pilot_claude_agentic.py
```

Cada script usa configurações predefinidas. Consulte o próprio script para conferir a tarefa, o modelo e a estratégia antes de executá-lo. As credenciais necessárias devem estar configuradas no ambiente ou no `.env`.

### Dashboard

Para visualizar e filtrar os resultados registrados:

```bash
streamlit run dashboard/app.py
```

O dashboard apresenta métricas e gráficos de qualidade, custo, tokens, tempo e iterações. Execuções piloto podem ser incluídas pelos filtros da página.

### Testes automatizados

Para executar os testes do projeto:

```bash
python -m pytest -q
```

Os testes automatizados usam clientes simulados e não precisam chamar as APIs dos modelos.

## Resultados e arquivos gerados

Os resultados são gravados localmente, preservando os artefatos existentes:

- `results/`: resultados individuais, metadados, testes gerados e registros do lote oficial;
- `results/piloto/`: resultados e registros de execuções piloto;
- `evaluations/`: avaliações humanas associadas aos experimentos.

Os testes gerados e seus metadados também são organizados por provedor, estratégia e complexidade dentro da pasta de resultados. Essas pastas são criadas durante a execução e não precisam existir previamente.

## Estrutura do projeto

```text
app/
  config.py                 # Modelos, preços e parâmetros do experimento
  context/docs/              # Documentação do JAVAL fornecida como contexto
  executor/                  # Execução dos testes gerados com Pytest
  experiment/                # Orquestração, orçamento, rate limit e registro do lote
  evaluation/                # Métricas, resultados e avaliações
  llm/                       # Adaptadores dos provedores de LLM
  strategies/                # Estratégias single-shot e agentic
  tasks/                     # Carregamento das tarefas experimentais
dashboard/                   # Aplicação Streamlit e carregamento de resultados
experiments/tasks.json       # Tarefas usadas pelo experimento
scripts/                     # Scripts auxiliares
 tests/                       # Testes automatizados do projeto
pilot_run.py                 # Piloto Claude single-shot
pilot_gemini_singleshot.py   # Piloto Gemini single-shot
pilot_claude_agentic.py      # Piloto Claude agentic
```
