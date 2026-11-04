# Arquitetura e execução

[← Índice](README.md)

## 1. Organização do repositório

```
TCC-JAVAL/
├── README.md                      # apenas o título "TCC-JAVAL"
├── javal-backend/
│   ├── README.md                  # documentação original do backend
│   ├── USER_STORIES.md            # US-01..US-08 (Given/When/Then)
│   ├── CI_EVIDENCE.md             # evidências Jenkins (imagens em docs/ci-evidence/)
│   ├── Jenkinsfile                # pipeline backend
│   ├── docker-compose.yml         # PostgreSQL 16 + aplicação
│   ├── docker-compose.jenkins.yml # Jenkins do backend (porta 8090)
│   └── production-system/         # aplicação Spring Boot
│       ├── pom.xml, mvnw, mvnw.cmd, Dockerfile
│       └── src/
│           ├── main/java/com/industrial/productionsystem/
│           │   ├── Application.java
│           │   ├── config/SecurityConfig.java
│           │   ├── controller/   (6 controllers)
│           │   ├── dto/          (15 DTOs)
│           │   ├── entity/       (5 entidades) + entity/enums/ (4 enums)
│           │   ├── exception/    (GlobalExceptionHandler, NotFoundException, InvalidCredentialsException)
│           │   ├── repository/   (5 repositórios Spring Data)
│           │   ├── security/     (JwtUtil, JwtAuthFilter, CompanyPrincipal)
│           │   └── service/      (6 services)
│           ├── main/resources/application.properties.example
│           └── test/ (java/… 25 classes; resources/application-test.properties)
└── javal-frontend/
    ├── src/ (App.tsx, pages/ 10, components/ 9, services/ 6, lib/ 5)
    ├── test/ (8 arquivos *.test.ts)
    ├── Dockerfile, Dockerfile.jenkins, docker-compose.yml, docker/nginx.conf
    ├── Jenkinsfile, vite.config.ts, package.json
```

Os dois módulos foram originalmente repositórios separados (`C14-INATEL/javal-backend` e `C14-INATEL/javal-frontend`, segundo os READMEs) e aqui estão juntos em um único repositório Git.

## 2. Backend — arquitetura em camadas

```
HTTP ─► JwtAuthFilter ─► SecurityFilterChain ─► Controller ─► Service ─► Repository ─► PostgreSQL
                                                    │             │
                                       @Valid (Bean Validation)   regras de negócio, exceções
                                                    ▼
                                         GlobalExceptionHandler ─► ErrorResponse (JSON)
```

| Camada | Responsabilidade | Observação |
|---|---|---|
| `controller` | Mapeia rotas, aplica `@Valid`, obtém a empresa via `@AuthenticationPrincipal CompanyPrincipal` e devolve `ResponseEntity` | Nenhum controller recebe `companyId` do cliente; sempre vem do token. |
| `service` | Regras de negócio, transições de estado, montagem de DTOs | `OrdemDeProducaoService`, `FalhaMaquinaService` e `DashboardService` usam `@Transactional`; `MaquinaService`, `ProdutoService` e `CompanyService` não. |
| `repository` | Spring Data JPA; consultas derivadas sempre com `companyId` | 3 consultas JPQL customizadas em `OrdemDeProducaoRepository`. |
| `entity` | Mapeamento JPA; enums persistidos como `STRING` | Esquema gerado pelo Hibernate (`ddl-auto`). Não há migrations. |
| `dto` | Contratos de entrada (`*Request`, com Bean Validation) e saída (`*Response`, com `from(entity)`) | `DashboardRequest` existe mas não é usado por nenhum endpoint. |
| `exception` | `GlobalExceptionHandler` (`@RestControllerAdvice`), `NotFoundException` (→ 404) e `InvalidCredentialsException` (→ 401) | Trata também erros do Spring MVC (400/404/405/415) e de integridade do banco (409). Ver [validacoes-e-erros.md](validacoes-e-erros.md). |
| `security` | Geração/validação de JWT e filtro de autenticação | Ver seção 4. |

## 3. Frontend — organização

| Pasta | Conteúdo |
|---|---|
| `src/App.tsx` | Rotas (React Router). `/` redireciona para `/login`. |
| `src/pages/` | `Login`, `Register`, `Dashboard`, `MachinesList`, `Machines` (cadastro), `Falhas`, `ProductsList`, `ProductNew`, `Orders`, `OrderNew` |
| `src/components/` | `AppLayout` (menu + botão Sair), `AuthLayout`, `ProtectedRoute`, `GuestRoute`, `ConfirmDialog`, badges de status, `StatCard`, ícones |
| `src/services/` | Uma função por chamada HTTP: `companies.ts`, `machines.ts`, `produtos.ts`, `orders.ts`, `falhas.ts`, `dashboard.ts` |
| `src/lib/` | `api.ts` (instância Axios + interceptors), `auth.ts` (sessão no `localStorage`), `validation.ts` (e-mail, CNPJ, máscaras), `registerErrors.ts` (tradução de erros), `formatters.ts` (datas pt-BR) |

### Rotas do frontend

| Rota | Componente | Guarda |
|---|---|---|
| `/` | redireciona para `/login` | — |
| `/login` | `Login` | `GuestRoute` (logado → `/dashboard`) |
| `/register` | `Register` | `GuestRoute` |
| `/dashboard` | `Dashboard` | `ProtectedRoute` (sem token → `/login`) |
| `/machines` | `MachinesList` | `ProtectedRoute` |
| `/machines/new` | `Machines` | `ProtectedRoute` |
| `/falhas` (aceita `?maquinaId=`) | `Falhas` | `ProtectedRoute` |
| `/products` | `ProductsList` | `ProtectedRoute` |
| `/products/new` | `ProductNew` | `ProtectedRoute` |
| `/orders` | `Orders` | `ProtectedRoute` |
| `/orders/new` | `OrderNew` | `ProtectedRoute` |

A guarda verifica apenas a **presença** de um token (`isAuthenticated()` em `src/lib/auth.ts`), não sua validade.

## 4. Comunicação frontend ↔ backend e segurança

1. **Cliente HTTP**: `src/lib/api.ts` cria uma instância Axios com `baseURL = VITE_API_BASE_URL || ""` e `Content-Type: application/json`.
2. **Proxy**: com `baseURL` vazio, as chamadas usam caminhos relativos `/api/...`.
   - Em desenvolvimento, o Vite repassa `/api` para `http://localhost:8080` (`vite.config.ts`).
   - No container, o Nginx repassa `/api/` para `http://host.docker.internal:8080` e reescreve o header `Origin` para `http://localhost:5173` (`docker/nginx.conf`). Com o CORS atual (que já aceita `5174`), essa reescrita deixou de ser necessária, mas continua no arquivo.
3. **Autenticação**:
   - `POST /api/companies/login` devolve `{ token, companyId, companyName, email }`.
   - O frontend grava esses dados no `localStorage` (`authToken`, `companyId`, `companyName`, `companyEmail`).
   - O interceptor de requisição envia `Authorization: Bearer <token>` lido **somente** do `localStorage` (não há mais *fallback* por variável de ambiente).
   - O interceptor de resposta, ao receber **401** fora das rotas públicas, limpa a sessão e redireciona para `/login`. O backend responde 401 para token ausente/inválido/expirado (▶), então o logout automático é acionado.
4. **Backend (`SecurityConfig.filterChain`)**:
   - CSRF desabilitado; sessão `STATELESS`.
   - `permitAll` para `/api/companies/register`, `/api/companies/login` e `/error` (página de erro interna do Spring); qualquer outra requisição exige autenticação.
   - `exceptionHandling.authenticationEntryPoint`: requisição não autenticada → **401** com corpo `ErrorResponse` em JSON (▶).
   - `JwtAuthFilter` (antes de `UsernamePasswordAuthenticationFilter`): lê `Authorization: Bearer`, valida assinatura/expiração (`JwtUtil.isValid`), extrai o claim `companyId`, carrega a `Company` e define `CompanyPrincipal` no contexto. Se a empresa não existir mais, a requisição segue não autenticada.
   - Não há papéis/perfis (authorities vazias): toda empresa autenticada tem o mesmo nível de acesso aos próprios dados.
   - **CORS**: origens lidas da propriedade `app.cors.allowed-origins` (lista separada por vírgula; padrão `http://localhost:5173,http://localhost:5174`); métodos GET, POST, PUT, PATCH, DELETE, OPTIONS; todos os headers. ▶ Origem fora da lista → 403 no pré-voo.
5. **JWT (`JwtUtil`)**: HS256; `sub` = e-mail; claim `companyId`; expiração `jwt.expiration` (padrão 86 400 000 ms = 24 h). O segredo vem de `jwt.secret`. ⚠️ `JwtUtil` contém um valor padrão *hardcoded* para `jwt.secret`, usado se a propriedade não for definida.

## 5. Dependências externas e integrações

| Dependência | Uso | Observação |
|---|---|---|
| PostgreSQL 16 | Persistência | Única integração externa em execução. |
| H2 | Banco dos testes (`@DataJpaTest` e perfil `test`) | Em memória. |
| Docker / Docker Compose | Subir banco, app, frontend e Jenkins | Opcional para rodar localmente. |
| Jenkins | CI | Disparo manual (README do backend). |

Não foram identificadas integrações com APIs de terceiros, filas, e-mail, cache ou armazenamento de arquivos.

---

## 6. Instruções para execução

### 6.1 Pré-requisitos e versões

| Ferramenta | Versão | Fonte |
|---|---|---|
| JDK | 21 (obrigatório) | `pom.xml` (`java.version`), `Dockerfile` (`eclipse-temurin:21`) |
| Maven | não precisa instalar; usar `mvnw` | `production-system/mvnw` |
| Node.js | 20+ | README do frontend; `Dockerfile` usa `node:20-alpine` |
| npm | o que acompanha o Node | `package-lock.json` |
| Docker + Docker Compose | qualquer versão com suporte a `depends_on.condition` | `docker-compose.yml` |
| PostgreSQL | 16 (via Docker) | `docker-compose.yml` |

### 6.2 Variáveis de ambiente e configuração do backend

O arquivo `src/main/resources/application.properties` **não é versionado** (`.gitignore`). Crie-o a partir do modelo:

```bash
cd javal-backend/production-system
cp src/main/resources/application.properties.example src/main/resources/application.properties
```

Propriedades/variáveis lidas pelo modelo:

| Variável | Propriedade | Padrão no modelo |
|---|---|---|
| `DB_HOST` | `spring.datasource.url` | `localhost` |
| `DB_PORT` | `spring.datasource.url` | `5433` |
| `DB_NAME` | `spring.datasource.url` | `javal_db` |
| `DB_USER` | `spring.datasource.username` | `javal_user` |
| `DB_PASSWORD` | `spring.datasource.password` | definido no modelo (não reproduzido) |
| `JWT_SECRET` | `jwt.secret` | definido no modelo (não reproduzido) — **troque por um segredo próprio de no mínimo 256 bits** |
| `JWT_EXPIRATION` | `jwt.expiration` | `86400000` |
| — | `app.cors.allowed-origins` | não está no modelo; padrão no código: `http://localhost:5173,http://localhost:5174` (`SecurityConfig`) |

Outras propriedades do modelo: `server.port=8080`, `spring.jpa.hibernate.ddl-auto=update`, `spring.jpa.show-sql=true`, dialeto PostgreSQL.

No `docker-compose.yml` do backend, o serviço `app` recebe `SPRING_DATASOURCE_URL`, `SPRING_DATASOURCE_USERNAME`, `SPRING_DATASOURCE_PASSWORD`, `JWT_SECRET` e `JWT_EXPIRATION`.

**Frontend** (opcionais):

| Variável | Uso |
|---|---|
| `VITE_API_BASE_URL` | URL base da API. Vazio = caminhos relativos (proxy Vite/Nginx). Também é `ARG` do `Dockerfile`. |

### 6.3 Banco de dados

- Subir só o banco: `cd javal-backend && docker-compose up -d db` → PostgreSQL em `localhost:5433` (porta 5432 no container), banco `javal_db`, usuário `javal_user`.
- **Migrations: não existem.** O esquema é criado/atualizado pelo Hibernate (`ddl-auto=update`) na primeira subida. Nos testes, `create-drop` (H2).
- Conferir tabelas: `docker exec -it javal-postgres psql -U javal_user -d javal_db -c "\dt"` → `companies`, `maquinas`, `produtos`, `ordens_producao`, `falhas_maquina`.
- Não há scripts de *seed*; os dados de teste precisam ser criados pela própria API (ver fluxo de preparação em [fluxos-do-sistema.md](fluxos-do-sistema.md)).

### 6.4 Iniciar o backend

**Opção A — tudo via Docker** (na pasta `javal-backend/`):
```bash
docker-compose up -d          # sobe db + app; API em http://localhost:8080
```

**Opção B — banco no Docker, app local**:
```bash
cd javal-backend
docker-compose up -d db
cd production-system
./mvnw spring-boot:run        # Windows: mvnw spring-boot:run
```

### 6.5 Iniciar o frontend

```bash
cd javal-frontend
npm install                   # ou npm ci
npm run dev                   # http://localhost:5173 (proxy /api → localhost:8080)
```

Via Docker: `docker compose up -d frontend` → `http://localhost:5174` (Nginx, proxy para `host.docker.internal:8080`).

### 6.6 Executar os testes existentes

**Backend** (em `javal-backend/production-system/`):
```bash
./mvnw test -Dspring.profiles.active=test                               # suíte completa
./mvnw test -Dspring.profiles.active=test -Dtest="*ControllerTest,*RepositoryTest"
./mvnw test -Dspring.profiles.active=test -Dtest="*ServiceTest,*EntityTest"
```
- ▶ Com `-Dspring.profiles.active=test`, a suíte completa (113 testes) passa sem PostgreSQL: tudo roda em H2.
- ⚠️ `ApplicationTests` (`@SpringBootTest`, sem `@ActiveProfiles`) sobe o contexto completo. Sem o perfil `test`, ele usa `application.properties` e precisa do PostgreSQL acessível. `UnauthenticatedAccessControllerTest` declara `@ActiveProfiles("test")` e roda em H2 de qualquer forma.
- A pipeline usa `-Dspring.profiles.active=test` e filtros que **excluem** `ApplicationTests`, `JwtUtilTest`, `JwtAuthFilterTest` e `CompanyServiceLoginTest` (ver [testes-existentes.md](testes-existentes.md)).
- No Windows, use `mvnw.cmd` (PowerShell/CMD). Em Git Bash, o `mvnw` pode não reconhecer um `JAVA_HOME` com espaços no caminho.
- Relatórios: `target/surefire-reports/`.

**Frontend** (em `javal-frontend/`):
```bash
npm run test         # vitest run + relatório JUnit em test-results.xml
npm run test:watch
npm run lint
```

### 6.7 Portas

| Serviço | Porta host | Origem |
|---|---|---|
| API Spring Boot | 8080 | `server.port`, compose do backend |
| PostgreSQL | 5433 → 5432 | compose do backend |
| Frontend (Vite dev) | 5173 | padrão Vite; origem CORS liberada |
| Frontend (Nginx/Docker) | 5174 → 80 | compose do frontend; origem CORS liberada |
| Jenkins do frontend | 9080 → 8080 e 50000 | compose do frontend |
| Jenkins do backend | 8090 → 8080 e 50001 → 50000 | `javal-backend/docker-compose.jenkins.yml` (o `Jenkinsfile` exige uma ferramenta JDK cadastrada como `JDK21`) |

### 6.8 Problemas comuns e soluções

| Sintoma | Causa provável | Solução |
|---|---|---|
| Backend não sobe: falha de conexão com o banco | PostgreSQL não está rodando ou porta diferente de 5433 | `docker-compose up -d db`; conferir `DB_PORT`. |
| Backend não sobe: propriedade/datasource ausente | `application.properties` não foi criado | Copiar de `application.properties.example`. |
| Compilação falha | JDK < 21 | Instalar JDK 21 e ajustar `JAVA_HOME`. |
| `401` em todas as rotas protegidas | Token ausente, malformado, expirado, assinado com outro segredo ou empresa removida | Fazer login de novo; garantir o mesmo `jwt.secret` entre geração e validação. |
| `403 Invalid CORS request` ao usar o frontend em outra porta | Origem fora de `app.cors.allowed-origins` | Usar o proxy (Vite ou Nginx) ou acrescentar a origem na propriedade `app.cors.allowed-origins`. |
| Cadastro de empresa retorna 400 "CNPJ deve estar no formato…" | CNPJ enviado sem máscara | Enviar `XX.XXX.XXX/XXXX-XX` (o frontend aplica a máscara). |
| `mvnw: Permission denied` (Linux/macOS) | Sem permissão de execução | `chmod +x mvnw`. |
| `ApplicationTests` falha localmente | Sem perfil `test` e sem banco | Rodar com `-Dspring.profiles.active=test` ou subir o PostgreSQL. |
| `Jenkinsfile` do backend falha com ferramenta `JDK21` não encontrada | Ferramenta não cadastrada no Jenkins | Em *Manage Jenkins → Tools*, cadastrar um JDK 21 com o nome `JDK21`. |
