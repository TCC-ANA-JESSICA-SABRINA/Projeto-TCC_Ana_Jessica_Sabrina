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
