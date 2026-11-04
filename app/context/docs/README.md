# JAVAL — Documentação técnica

> Documentação gerada a partir da leitura integral do código-fonte do repositório `TCC-JAVAL` (backend `javal-backend/` e frontend `javal-frontend/`), incluindo testes e arquivos de configuração. Objetivo: servir como **contexto comum** para as estratégias *single-shot* e *agentic* de geração e avaliação de testes de API e testes automatizados com LLMs.
>
> **Versão do código documentada:** branch `main` congelada na tag `v-tcc-baseline`. Inclui as correções de API e frontend do commit `d76860f` e o alinhamento de `USER_STORIES.md` e da tela de ordens feito em seguida.
>
> **Convenção de confiabilidade usada em todos os documentos**
>
> | Marcador | Significado |
> |---|---|
> | ✅ **Confirmado** | Comportamento lido diretamente no código (arquivo e método citados). |
> | ▶ **Executado** | Além de lido no código, foi observado em execução em 01/11/2026: (1) aplicação com o perfil `test` (H2 em memória, porta 18080) e requisições HTTP reais; (2) `docker-compose` completo (PostgreSQL 16 + backend na 8080 + frontend Nginx na 5174), com requisições à API e uso das telas em navegador. Os dados de teste criados no PostgreSQL usam e-mails `qa-*@teste.com`. |
> | 🔎 **Inferido** | Dedução a partir do código + comportamento padrão do framework (Spring Boot 3.2.5 / Spring Security 6.2). Não foi executado. |
> | ⚠️ **Necessita validação** | Não pode ser confirmado só pela leitura nem foi executado; deve ser verificado por uma pessoa. |
> | ❌ **Divergência** | O código contradiz outro artefato do projeto (README, histórias de usuário, frontend). |
>
> A documentação não altera o código-fonte. Nenhuma credencial é reproduzida aqui.

## 1. Visão geral

O **JAVAL** é um sistema web **multiempresa** de gestão de produção industrial, desenvolvido na disciplina C14 – Engenharia de Software (INATEL), conforme `javal-backend/README.md`.

Cada empresa (tenant) se cadastra, faz login e passa a gerenciar, de forma isolada das demais:

- **Produtos** (nome e tempo de produção unitário);
- **Máquinas** (nome, tipo, capacidade por hora e status `ATIVA` / `INATIVA` / `MANUTENCAO`);
- **Ordens de produção** (produto + máquina + quantidade, com ciclo `PENDENTE → EM_PRODUCAO → FINALIZADA`, ou `PENDENTE → CANCELADA`);
- **Falhas de máquina** (descrição + severidade; o registro coloca a máquina em manutenção e a resolução da última falha aberta restaura o status anterior);
- **Dashboard** com contadores e ranking das máquinas.

**Problema que resolve:** centralizar o controle de equipamentos, ordens e ocorrências de falha de uma unidade fabril, bloqueando operações inconsistentes (ex.: criar ordem em máquina inativa, iniciar ordem em máquina em manutenção, excluir máquina com histórico, resolver duas vezes a mesma falha).

### Stack resumida

| Camada | Tecnologia | Evidência |
|---|---|---|
| Backend | Java 21, Spring Boot 3.2.5 (Web, Data JPA, Validation, Security), Lombok, jjwt 0.11.5 | `javal-backend/production-system/pom.xml` |
| Banco | PostgreSQL 16 (execução), H2 em memória (testes) | `javal-backend/docker-compose.yml`, `src/test/resources/application-test.properties` |
| Frontend | React 19, TypeScript ~5.9, Vite 8, React Router 7, Axios, Tailwind 4 | `javal-frontend/package.json` |
| Testes backend | JUnit 5, Mockito, Spring Test (`@WebMvcTest`, `@DataJpaTest`, `@SpringBootTest` + MockMvc), spring-security-test | `pom.xml`, `src/test/java/...` |
| Testes frontend | Vitest 3 (ambiente `node`) | `javal-frontend/vite.config.ts` |
| CI | Jenkins (um `Jenkinsfile` por módulo), Docker | `javal-backend/Jenkinsfile`, `javal-frontend/Jenkinsfile` |

### Números do código analisado

| Item | Quantidade |
|---|---|
| Controllers REST | 6 |
| Endpoints HTTP | **19** (2 públicos, 17 autenticados) |
| Entidades JPA | 5 (+4 enums) |
| Regras de negócio explícitas | 21 (RN001–RN021) + 6 regras de validação de entrada (RV01–RV06) |
| Classes de teste backend / métodos `@Test` | 25 / 113 (▶ 113 aprovados em `./mvnw test -Dspring.profiles.active=test`) |
| Arquivos de teste frontend / casos `it()` | 8 / 44 (▶ 44 aprovados em `npx vitest run`) |
| Telas (rotas) do frontend | 10 |

## 2. Índice

| Documento | Conteúdo |
|---|---|
| [arquitetura.md](arquitetura.md) | Tecnologias, módulos, camadas, comunicação front↔back, segurança, **instruções de execução**, portas e problemas comuns |
| [funcionalidades.md](funcionalidades.md) | Mapeamento de cada funcionalidade (front, endpoints, services, entidades, validações, erros) |
| [api-endpoints.md](api-endpoints.md) | Os 19 endpoints com request/response, códigos HTTP, efeitos no banco e dependências |
| [regras-de-negocio.md](regras-de-negocio.md) | RN001–RN021 (explícitas), RV01–RV06 (validação), comportamentos observados e ambiguidades |
| [modelo-de-dados.md](modelo-de-dados.md) | Entidades, tabelas, colunas (DDL real), relacionamentos, restrições e diagrama |
| [fluxos-do-sistema.md](fluxos-do-sistema.md) | Fluxos ponta a ponta, alternativos e de erro |
| [validacoes-e-erros.md](validacoes-e-erros.md) | Validações de entrada e de negócio, `GlobalExceptionHandler`, respostas 401/404/405/409/415, tratamento no frontend |
| [testes-existentes.md](testes-existentes.md) | Inventário dos testes, o que cobrem e lacunas |
| [matriz-rastreabilidade.md](matriz-rastreabilidade.md) | Funcionalidade × regra × endpoint × componentes × cenários × cobertura atual |
| [catalogo-cenarios-teste.md](catalogo-cenarios-teste.md) | Cenários de teste de API (baixa, média e alta complexidade) |
| [riscos-e-lacunas.md](riscos-e-lacunas.md) | Riscos, divergências remanescentes, pontos frágeis e itens para validação humana |

## 3. Pontos que mais afetam a geração de testes

Resumo do que um gerador de testes (humano ou LLM) precisa saber antes de escrever o primeiro caso — detalhes em [validacoes-e-erros.md](validacoes-e-erros.md) e [riscos-e-lacunas.md](riscos-e-lacunas.md):

1. **Erros de negócio retornam 400, não 409/422.** Duplicidade de e-mail/CNPJ verificada pelo service, transições de estado inválidas, falha já resolvida e exclusões bloqueadas usam `IllegalArgumentException` → HTTP 400. Recurso inexistente ou de outra empresa → 404. ▶
2. **Login inválido retorna 401** `"Email ou senha inválidos"` (mesma mensagem para e-mail inexistente e senha errada). ▶
3. **Requisição sem token, com token inválido/expirado ou com esquema diferente de `Bearer` → 401** com corpo JSON `ErrorResponse` (`"Autenticação necessária: token ausente, inválido ou expirado"`). ▶
4. **Entradas malformadas retornam 4xx, não 500:** JSON malformado, corpo ausente, enum inválido, número fora do limite de `Integer` e tipo errado → 400; `?status` ausente ou inválido → 400; `{id}` não numérico → 400; rota inexistente → 404; método não suportado → 405; `Content-Type` diferente de JSON → 415. ▶
5. **Textos têm tamanho máximo validado** (descrição da falha 500; demais textos 255; senha 6–72) → 400 Validation Failed. ▶
6. **Violação de restrição do banco** (ex.: dois cadastros simultâneos com o mesmo e-mail) → **409** `"Operação viola uma restrição de integridade dos dados"`. ▶
7. **Resolver uma falha já resolvida → 400** `"Falha já está resolvida"`, sem alterar dados. ▶
8. **Iniciar ordem com máquina `INATIVA` é permitido**; só `MANUTENCAO` bloqueia o início. Criar ordem com máquina em `MANUTENCAO` também é permitido. ✅
9. O CNPJ deve estar **com máscara** (`XX.XXX.XXX/XXXX-XX`); só o formato é validado no backend, não os dígitos verificadores. ▶
10. Não há endpoints de atualização (PUT) nem de consulta por ID (GET `/{id}`) para nenhum recurso. ✅
