# Regras de negócio

[← Índice](README.md)

Caminho base das evidências: `javal-backend/production-system/src/main/java/com/industrial/productionsystem/`.

O documento tem três partes:
- **Parte A** — regras **explícitas** no código (RN001–RN021) ✅
- **Parte B** — regras de **validação de entrada** (RV01–RV06) ✅
- **Parte C** — comportamentos observados, lacunas e ambiguidades (CI01–CI17)

Códigos HTTP: `IllegalArgumentException` → 400; `InvalidCredentialsException` → 401; `NotFoundException` → 404; `MethodArgumentNotValidException` → 400 com lista `fields`; falha de autenticação no filtro → 401 (ver [validacoes-e-erros.md](validacoes-e-erros.md)). Regras marcadas com ▶ tiveram o caminho positivo e/ou negativo observado em execução (perfil `test`, H2).

---

## Parte A — Regras explícitas

### RN001 — E-mail de empresa único
- **Descrição:** não pode existir duas empresas com o mesmo e-mail.
- **Condição:** `companyRepository.existsByEmail(email)` retorna `false`.
- **Esperado:** cadastro segue para a verificação de CNPJ.
- **Se violada:** `IllegalArgumentException("Email já cadastrado")` → **400**; nada é salvo e a senha não é criptografada.
- **Funcionalidade / endpoint:** Cadastro de empresa / `POST /api/companies/register`.
- **Evidência:** `service/CompanyService.register`; reforço no banco: `Company.email` `unique = true`.
- **Positivos:** e-mail novo → 201.
- **Negativos:** e-mail já usado → 400 com `message = "Email já cadastrado"`.
- **Exceções/limites:** a comparação é feita com o valor exato enviado: ▶ com `a@teste.com` cadastrado, `A@TESTE.COM` foi aceito (em H2 e em PostgreSQL 16 — CI15). A verificação de e-mail ocorre **antes** da de CNPJ: se ambos estiverem duplicados, a mensagem é a de e-mail. Em cadastros simultâneos, a restrição `UNIQUE` do banco é a última barreira → 409 (CI12).

### RN002 — CNPJ de empresa único
- **Descrição:** não pode existir duas empresas com o mesmo CNPJ.
- **Condição:** `existsByCnpj(cnpj)` retorna `false` (verificado depois de RN001).
- **Se violada:** `IllegalArgumentException("CNPJ já cadastrado")` → **400**.
- **Endpoint:** `POST /api/companies/register`.
- **Evidência:** `CompanyService.register`; `Company.cnpj` `unique = true`.
- **Positivos:** CNPJ novo → 201. **Negativos:** CNPJ repetido com e-mail novo → 400 "CNPJ já cadastrado".
- **Exceções:** comparação textual da string mascarada (o formato é obrigatório por RV01, então todo CNPJ salvo via API tem máscara).

### RN003 — Senha armazenada com hash BCrypt
- **Descrição:** a senha é persistida com `BCryptPasswordEncoder` e nunca é devolvida na resposta.
- **Evidência:** `config/SecurityConfig.passwordEncoder`; `CompanyService.register` (`passwordEncoder.encode`); `CompanyRegisterResponse` não tem campo de senha.
- **Positivos:** resposta do cadastro sem `password`; coluna `companies.password` com hash.
- **Negativos:** n/a.

### RN004 — Autenticação por e-mail e senha com mensagem única de erro ▶
- **Descrição:** login exige e-mail cadastrado e senha que confere com o hash.
- **Se violada (e-mail inexistente **ou** senha errada):** `InvalidCredentialsException("Email ou senha inválidos")` → **401** com `error = "Unauthorized"` (mesma resposta nos dois casos, sem revelar qual dado está errado).
- **Endpoint:** `POST /api/companies/login`.
- **Evidência:** `CompanyService.login`; `exception/InvalidCredentialsException`; `GlobalExceptionHandler.handleInvalidCredentials`.
- **Positivos:** credenciais corretas → 200 com `token`, `companyId`, `companyName`, `email`.
- **Negativos:** e-mail desconhecido → 401; senha incorreta → 401; campos vazios → 400 (RV02, validado antes).
- **Rastreio:** compatível com US-02 cenário 2 e com `getLoginErrorMessage` do frontend.

### RN005 — Emissão de token JWT
- **Descrição:** login bem-sucedido gera JWT HS256 com `sub = email`, claim `companyId`, `iat` e `exp = agora + jwt.expiration` (padrão 24 h).
- **Evidência:** `security/JwtUtil.generateToken`; `CompanyService.login`.
- **Positivos:** token decodificado contém `companyId` igual ao da empresa.
- **Exceções:** expiração configurável por `JWT_EXPIRATION`.

### RN006 — Acesso autenticado obrigatório (exceto cadastro e login)
- **Descrição:** todas as rotas, exceto `/api/companies/register` e `/api/companies/login`, exigem token válido de uma empresa existente.
- **Condições para autenticar:** header `Authorization` começando com `Bearer `; token com assinatura válida e não expirado; `companyId` do token existente no banco.
- **Se violada:** a requisição segue sem autenticação e é barrada pelo Spring Security; o `AuthenticationEntryPoint` de `SecurityConfig` responde **401** em JSON (`ErrorResponse`, `error = "Unauthorized"`, `message = "Autenticação necessária: token ausente, inválido ou expirado"`). ▶
- **Evidência:** `config/SecurityConfig.filterChain` e `unauthorizedEntryPoint`; `security/JwtAuthFilter.doFilterInternal`; `JwtUtil.isValid`.
- **Negativos:** sem header (▶); esquema `Basic` (▶); token adulterado (▶); token expirado (🔎); token de empresa removida (🔎).
- **Rastreio:** atende US-02 cenário 3 (401).

### RN007 — Isolamento multiempresa
- **Descrição:** todo recurso é lido/alterado somente dentro da empresa do token. Buscas por ID usam `findByIdAndCompanyId`; listagens usam `findByCompanyId`. ID de outra empresa é tratado como inexistente.
- **Se violada:** `NotFoundException` → **404** com a mesma mensagem de "não encontrado".
- **Endpoints:** todos os autenticados.
- **Evidência:** repositórios (`MaquinaRepository`, `ProdutoRepository`, `OrdemDeProducaoRepository`, `FalhaMaquinaRepository`) e todos os services; controllers usam `principal.getId()`.
- **Positivos:** listagem retorna só itens da empresa A.
- **Negativos:** empresa B tentando alterar/excluir/usar recurso de A → 404.
- **Exceção:** `GET /api/falhas/maquina/{maquinaId}` com máquina de outra empresa retorna **200 com lista vazia** (não 404), pois não valida a máquina (ver CI06). Na criação de máquina, um campo `companyId` enviado no corpo é ignorado (não existe em `MaquinaRequest`).

### RN008 — Status inicial da máquina
- **Descrição:** máquina criada com `status = ATIVA`, a menos que o corpo traga `status` (opcional), que então é usado — inclusive `MANUTENCAO` ou `INATIVA`.
- **Evidência:** `entity/Maquina` (construtor define `ATIVA`); `service/MaquinaService.criar`; comentário em `dto/MaquinaRequest`.
- **Positivos:** sem `status` → `ATIVA`; com `status: "INATIVA"` → `INATIVA`.
- **Negativos:** `status` com valor fora do enum → 400 Bad Request por erro de desserialização (▶ CI01).

### RN009 — Alteração manual do status da máquina
- **Descrição:** o status pode ser trocado para qualquer valor do enum, sem restrição de transição, desde que a máquina pertença à empresa.
- **Se violada:** `?status` ausente → 400 "Parâmetro obrigatório ausente: status" (▶); valor fora do enum ou em minúsculas → 400 "Valor inválido para o parâmetro: status" (▶); máquina inexistente → 404 "Máquina não encontrada" (▶). A verificação `status == null` do service ("Status não pode ser nulo") permanece no código, mas não é alcançável via HTTP.
- **Endpoint:** `PATCH /api/maquinas/{id}/status?status=…`.
- **Evidência:** `MaquinaService.alterarStatus`.
- **Exceções:** não considera falhas abertas nem ordens em produção (ver CI08); não altera `statusAnteriorManutencao`.

### RN010 — Exclusão de máquina condicionada a não haver vínculos
- **Descrição:** máquina só pode ser excluída se não tiver **nenhuma** falha (aberta ou resolvida) **nem nenhuma** ordem (qualquer status) vinculada.
- **Se violada:** `IllegalArgumentException("Não é possível excluir máquina com falhas ou ordens vinculadas")` → **400**. Máquina inexistente/de outra empresa → 404 "Máquina não encontrada" (verificado antes dos vínculos).
- **Endpoint:** `DELETE /api/maquinas/{id}` → 204 em caso de sucesso.
- **Evidência:** `MaquinaService.deletar` (`existsByMaquinaIdAndCompanyId` em falhas e ordens).
- **Positivos:** máquina recém-criada → 204. **Negativos:** máquina com ordem cancelada → 400; com falha resolvida → 400.

### RN011 — Exclusão de produto condicionada a não haver ordens
- **Descrição:** produto só pode ser excluído se não houver ordens (qualquer status) vinculadas.
- **Se violada:** `IllegalArgumentException("Não é possível excluir produto com ordens vinculadas")` → 400; inexistente → 404 "Produto não encontrado".
- **Endpoint:** `DELETE /api/produtos/{id}` → 204.
- **Evidência:** `ProdutoService.deletar`.

### RN012 — Criação de ordem: status inicial e pertencimento
- **Descrição:** ordem é criada sempre com `status = PENDENTE`, `dataInicio = null`, `dataFim = null`. Produto e máquina precisam pertencer à empresa.
- **Ordem de verificação:** empresa → produto → máquina → status da máquina.
- **Se violada:** produto não encontrado → 404 "Produto não encontrado nesta empresa"; máquina não encontrada → 404 "Máquina não encontrada nesta empresa".
- **Endpoint:** `POST /api/ordens` → 201.
- **Evidência:** `OrdemDeProducaoService.criar`.
- **Observação:** `OrdemRequest` não tem campo `status`; qualquer `status` enviado é ignorado.

### RN013 — Máquina INATIVA não recebe ordens
- **Condição:** `maquina.status != INATIVA` no momento da criação.
- **Se violada:** `IllegalArgumentException("Máquina está inativa e não pode receber ordens")` → 400.
- **Evidência:** `OrdemDeProducaoService.criar`.
- **Positivos:** máquina `ATIVA` → 201; máquina **`MANUTENCAO` → 201** (permitido).
- **Negativos:** máquina `INATIVA` → 400.

### RN014 — Iniciar ordem somente se PENDENTE
- **Esperado:** `status → EM_PRODUCAO`, `dataInicio = agora`.
- **Se violada:** `IllegalArgumentException("Apenas ordens PENDENTES podem ser iniciadas")` → 400.
- **Endpoint:** `POST /api/ordens/{id}/iniciar` → 200.
- **Evidência:** `OrdemDeProducaoService.iniciar`.
- **Negativos:** ordem `EM_PRODUCAO`, `FINALIZADA` ou `CANCELADA` → 400.

### RN015 — Máquina em MANUTENCAO impede o início da ordem
- **Condição:** máquina da ordem `!= MANUTENCAO` (checado **depois** de RN014).
- **Se violada:** `IllegalArgumentException("Máquina em manutenção, não é possível iniciar a ordem")` → 400.
- **Evidência:** `OrdemDeProducaoService.iniciar`.
- **Exceções:** máquina `INATIVA` **não** impede o início (ver CI09).

### RN016 — Finalizar ordem somente se EM_PRODUCAO
- **Esperado:** `status → FINALIZADA`, `dataFim = agora`.
- **Se violada:** `IllegalArgumentException("Apenas ordens EM_PRODUCAO podem ser finalizadas")` → 400.
- **Endpoint:** `POST /api/ordens/{id}/finalizar` → 200.
- **Evidência:** `OrdemDeProducaoService.finalizar`.
- **Exceções:** não verifica o status atual da máquina.

### RN017 — Cancelar ordem somente se PENDENTE
- **Esperado:** `status → CANCELADA`, `dataFim = agora`.
- **Se violada:** `IllegalArgumentException("Apenas ordens PENDENTES podem ser canceladas")` → 400.
- **Endpoint:** `POST /api/ordens/{id}/cancelar` → 200.
- **Evidência:** `OrdemDeProducaoService.cancelar`.
- **Negativos:** `EM_PRODUCAO`, `FINALIZADA`, `CANCELADA` → 400.
- **Frontend:** o botão "Cancelar" só aparece para `PENDENTE` (`Orders.tsx`, `canCancel`), coerente com a regra.

Máquina de estados resultante (RN012–RN017):

```
             criar (máquina ≠ INATIVA)
                     │
                     ▼
               ┌──────────┐  iniciar (máquina ≠ MANUTENCAO)  ┌─────────────┐  finalizar  ┌────────────┐
               │ PENDENTE │ ───────────────────────────────► │ EM_PRODUCAO │ ──────────► │ FINALIZADA │
               └──────────┘                                  └─────────────┘             └────────────┘
                     │ cancelar
                     ▼
               ┌───────────┐
               │ CANCELADA │      (todas as demais transições → 400)
               └───────────┘
```

### RN018 — Registrar falha coloca a máquina em manutenção
- **Descrição:** ao registrar falha: `status = ABERTA`, `dataAbertura = agora`, vinculada à máquina e à empresa. Em seguida, se a máquina **não** estava em `MANUTENCAO`, o status atual é salvo em `statusAnteriorManutencao`; a máquina passa para `MANUTENCAO`.
- **Se violada:** empresa inexistente → 404 "Empresa não encontrada"; máquina inexistente/de outra empresa → 404 "Máquina não encontrada".
- **Endpoint:** `POST /api/falhas` → 201.
- **Evidência:** `FalhaMaquinaService.registrar`, `construirFalha`, `colocarMaquinaEmManutencao`; `FalhaMaquina.prePersist`.
- **Positivos:** máquina `ATIVA` → `MANUTENCAO` com anterior `ATIVA`; máquina `INATIVA` → `MANUTENCAO` com anterior `INATIVA`.
- **Exceções:** máquina já em `MANUTENCAO` (por falha anterior) mantém o `statusAnteriorManutencao` original; máquina posta em `MANUTENCAO` **manualmente** fica com anterior `null`. A falha é aceita para máquina em qualquer status, inclusive `INATIVA`. Ordens `EM_PRODUCAO` da máquina não são afetadas.

### RN019 — Resolver falha e restaurar o status da máquina
- **Descrição:** `status = RESOLVIDA`, `dataResolucao = agora`. Depois, se **não houver mais nenhuma falha `ABERTA`** na máquina, ela volta para `statusAnteriorManutencao` (ou `ATIVA`, se for `null`) e o campo anterior é limpo. Se ainda houver falha aberta, a máquina permanece como está.
- **Se violada:** falha inexistente/de outra empresa → 404 "Falha não encontrada".
- **Endpoint:** `PATCH /api/falhas/{id}/resolver` (sem corpo) → 200.
- **Evidência:** `FalhaMaquinaService.resolver`, `tentarReativarMaquina`.
- **Positivos:** única falha aberta resolvida → máquina volta ao status anterior; duas abertas, uma resolvida → continua `MANUTENCAO`.
- **Exceções:** só se aplica a falhas `ABERTA` (ver RN021). A restauração sobrescreve qualquer status que a máquina tenha naquele momento (ex.: máquina posta manualmente como `INATIVA` enquanto havia falha aberta volta ao status anterior — ver A03 em [riscos-e-lacunas.md](riscos-e-lacunas.md)).

### RN020 — Métricas do dashboard por empresa
- **Descrição:** `GET /api/dashboard` devolve, para a empresa do token:
  - `totalMaquinas`, `maquinasAtivas`, `maquinasInativas`, `maquinasEmManutencao` (contagens);
  - `totalProdutos`;
  - `totalOrdens`, `ordensPendentes`, `ordensEmProducao`, `ordensFinalizada` (sem contador de `CANCELADA`; elas entram só em `totalOrdens`);
  - `totalUnidadesProduzidas` = soma de `quantidade` das ordens `FINALIZADA` (0 se não houver);
  - `totalUnidadesEmAberto` = soma de `quantidade` das ordens `PENDENTE` + `EM_PRODUCAO`;
  - `topMaquinas`: até 5 máquinas com ordens finalizadas, ordenadas por **número** de ordens finalizadas (decrescente), com `unidadesProduzidas`.
- **Evidência:** `DashboardService.getDashboard`; consultas em `OrdemDeProducaoRepository` (`sumQuantidadeByCompanyIdAndStatus`, `sumQuantidadeByCompanyIdAndStatusIn`, `findFinalizadasComMaquina`).
- **Positivos:** empresa sem dados → todos os contadores 0 e `topMaquinas: []`.
- **Exceções:** empate no ranking tem ordem indefinida (agrupamento em `HashMap`); máquinas sem ordens finalizadas não aparecem; o campo `request` sai `null` (DTO `DashboardRequest` não usado). Não há filtros por período.

### RN021 — Falha já resolvida não pode ser resolvida novamente ▶
- **Descrição:** a resolução só é aceita para falhas com `status = ABERTA`.
- **Condição:** `falha.status != RESOLVIDA` (verificado depois de localizar a falha na empresa).
- **Se violada:** `IllegalArgumentException("Falha já está resolvida")` → **400**; nada é gravado (`dataResolucao` original preservada; máquina não é alterada).
- **Endpoint:** `PATCH /api/falhas/{id}/resolver`.
- **Evidência:** `FalhaMaquinaService.resolver` (guarda antes de `setStatus`); testes `FalhaMaquinaServiceTest.resolverFalhaJaResolvida` e `FalhaMaquinaControllerTest.deveRetornar400QuandoFalhaJaResolvida`.
- **Positivos:** falha `ABERTA` → 200 (RN019).
- **Negativos:** segunda resolução da mesma falha → 400 (▶).
- **Casos de exceção:** falha inexistente ou de outra empresa → 404 "Falha não encontrada" (verificado antes da guarda).
- **Rastreio:** atende US-08 cenário 3.

---

## Parte B — Regras de validação de entrada (Bean Validation)

Violação → 400 `"Validation Failed"`, `message = "Um ou mais campos são inválidos"`, `fields[]` com `field` e `message`. Evidência: pacote `dto/` + `exception/GlobalExceptionHandler.handleValidation`.

| ID | DTO / endpoint | Campo | Regra | Mensagem |
|---|---|---|---|---|
| RV01 | `CompanyRegisterRequest` / `POST /api/companies/register` | `name` | `@NotBlank` + `@Size(max=255)` | Nome da empresa é obrigatório / Nome da empresa deve ter no máximo 255 caracteres |
| | | `cnpj` | `@NotBlank` + `@Pattern \d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}` | CNPJ é obrigatório / CNPJ deve estar no formato XX.XXX.XXX/XXXX-XX |
| | | `email` | `@NotBlank` + `@Email` + `@Size(max=255)` | Email é obrigatório / Email inválido / Email deve ter no máximo 255 caracteres |
| | | `phone` | `@NotBlank` + `@Size(max=255)` | Telefone é obrigatório / Telefone deve ter no máximo 255 caracteres |
| | | `responsibleName` | `@NotBlank` + `@Size(max=255)` | Nome do responsável é obrigatório / Nome do responsável deve ter no máximo 255 caracteres |
| | | `password` | `@NotBlank` + `@Size(min=6)` + `@Size(max=72)` | Senha é obrigatória / Senha deve ter no mínimo 6 caracteres / Senha deve ter no máximo 72 caracteres |
| RV02 | `LoginRequest` / `POST /api/companies/login` | `email` | `@NotBlank` + `@Email` | Email é obrigatório / Email inválido |
| | | `password` | `@NotBlank` | Senha é obrigatória |
| RV03 | `MaquinaRequest` / `POST /api/maquinas` | `nome` | `@NotBlank` + `@Size(max=255)` | Nome da máquina é obrigatório / Nome da máquina deve ter no máximo 255 caracteres |
| | | `tipo` | `@NotBlank` + `@Size(max=255)` | Tipo da máquina é obrigatório / Tipo da máquina deve ter no máximo 255 caracteres |
| | | `capacidadePorHora` | `@NotNull` + `@Min(1)` | Capacidade por hora é obrigatória / Capacidade deve ser maior que zero |
| | | `status` | opcional (enum; valor inválido → 400 Bad Request, não Validation Failed) | — |
| RV04 | `ProdutoRequest` / `POST /api/produtos` | `nome` | `@NotBlank` + `@Size(max=255)` | Nome do produto é obrigatório / Nome do produto deve ter no máximo 255 caracteres |
| | | `tempoProducaoUnitario` | `@NotNull` + `@Min(1)` | Tempo de produção unitário é obrigatório / Tempo de produção deve ser maior que zero |
| RV05 | `OrdemRequest` / `POST /api/ordens` | `produtoId` | `@NotNull` | Produto é obrigatório |
| | | `maquinaId` | `@NotNull` | Máquina é obrigatória |
| | | `quantidade` | `@NotNull` + `@Min(1)` | Quantidade é obrigatória / Quantidade deve ser maior que zero |
| RV06 | `FalhaMaquinaRequest` / `POST /api/falhas` | `maquinaId` | `@NotNull` | ID da máquina é obrigatório |
| | | `descricao` | `@NotBlank` + `@Size(max=500)` | Descrição da falha é obrigatória / Descrição da falha deve ter no máximo 500 caracteres |
| | | `severidade` | `@NotNull` (enum `BAIXA`/`MEDIA`/`ALTA`/`CRITICA`) | Severidade é obrigatória |

Os limites `@Size(max)` coincidem com o tamanho das colunas no banco (255 por padrão; 500 em `descricao`), de modo que um texto aceito pela validação sempre cabe na coluna. ▶ Mensagens confirmadas em execução: "Senha deve ter no máximo 72 caracteres", "Nome do produto deve ter no máximo 255 caracteres", "Descrição da falha deve ter no máximo 500 caracteres".

Limites **não** validados: formato/tamanho mínimo do telefone, dígitos verificadores do CNPJ (só o frontend valida), valor máximo de números (o limite é o tipo `Integer`; acima disso → 400 Bad Request por desserialização).

---

## Parte C — Comportamentos observados, lacunas e ambiguidades

Os IDs CI01–CI14 foram mantidos da versão anterior desta documentação para preservar a rastreabilidade; a coluna **Situação** indica o que mudou com o commit `d76860f`.

| ID | Comportamento atual | Situação | Evidência | Impacto nos testes |
|---|---|---|---|---|
| CI01 | JSON malformado, corpo ausente ou enum inválido no corpo (ex.: `"severidade": "URGENTE"`) → **400** `"Corpo da requisição ausente, mal formatado ou com valores inválidos"`. | ▶ corrigido (antes 500) | `GlobalExceptionHandler.handleNotReadable` | Oráculo: 400 com `error = "Bad Request"` (não `Validation Failed`, sem `fields`). |
| CI02 | `PATCH /api/maquinas/{id}/status` sem `?status` → 400 "Parâmetro obrigatório ausente: status"; `?status=XYZ` ou `?status=ativa` → 400 "Valor inválido para o parâmetro: status". | ▶ corrigido (antes 500) | `handleMissingParameter`, `handleTypeMismatch` | Atende US-04 cenário 3 (400). |
| CI03 | Resolver falha já resolvida → 400 "Falha já está resolvida", sem efeitos. | ▶ corrigido — virou a regra RN021 | `FalhaMaquinaService.resolver` | Atende US-08 cenário 3. |
| CI04 | ID não numérico no caminho (ex.: `/api/ordens/abc/iniciar`) → 400 "Valor inválido para o parâmetro: id". | ▶ corrigido (antes 500) | `handleTypeMismatch` | Teste de borda. |
| CI05 | Rota inexistente (com token) → 404 "Recurso não encontrado"; método não suportado (ex.: `PUT /api/produtos/1`) → 405; `Content-Type: text/plain` em POST → 415. Sem token, qualquer rota protegida → 401 antes do roteamento. | ▶ corrigido (antes 500) | `handleNoResource`, `handleMethodNotSupported`, `handleMediaTypeNotSupported` | Testes de robustez. |
| CI06 | `GET /api/falhas/maquina/{maquinaId}` para máquina inexistente ou de outra empresa → **200 `[]`**. | ▶ inalterado | `FalhaMaquinaService.listarPorMaquina` não valida a máquina | Teste de isolamento deve esperar lista vazia, não 404. |
| CI07 | Várias ordens podem estar `EM_PRODUCAO` na mesma máquina; `capacidadePorHora`/`tempoProducaoUnitario` não entram em cálculo algum. | ✅ inalterado | `OrdemDeProducaoService.iniciar` | Não criar cenários de capacidade. |
| CI08 | Alteração manual de status ignora falhas abertas: é possível pôr como `ATIVA` uma máquina com falha `ABERTA`; pôr como `MANUTENCAO` não cria falha. | ✅ inalterado | `MaquinaService.alterarStatus` | Ambiguidade de requisito (A02). |
| CI09 | Ordem pode ser **iniciada** com máquina `INATIVA` (desativada depois da criação da ordem). | ✅ inalterado | `iniciar` só testa `MANUTENCAO` | Documentar como comportamento atual (A01). |
| CI10 | Registrar falha não afeta ordens `EM_PRODUCAO` da máquina; elas podem ser finalizadas com a máquina em `MANUTENCAO`. | ✅ inalterado | `FalhaMaquinaService.registrar`; `finalizar` | — |
| CI11 | Textos acima do tamanho da coluna → 400 Validation Failed (`descricao` > 500; demais > 255). | ▶ corrigido (antes 500 por erro de banco) | `@Size` nos DTOs | Testes de limite: 500/501 e 255/256 caracteres. |
| CI12 | Cadastros simultâneos com o mesmo e-mail/CNPJ: a verificação do service não é atômica; quem passa por ela e esbarra na restrição `UNIQUE` recebe **409** "Operação viola uma restrição de integridade dos dados"; nunca são gravadas duas empresas iguais. | ▶ alterado (antes 500) — 12 requisições paralelas: 1×201, 4×409, 7×400 | `handleDataIntegrity`; `@Column(unique = true)` | Teste de concorrência: aceitar 400 **ou** 409 nas perdedoras; exigir exatamente uma 201. |
| CI13 | Desempate no ranking do dashboard é indefinido. | ✅ inalterado | `Collectors.groupingBy` sobre `HashMap` + `sorted` estável | Não testar a ordem entre máquinas empatadas. |
| CI14 | `quantidade`, `capacidadePorHora` ou `tempoProducaoUnitario` acima do limite de `Integer` (ex.: 3000000000) ou com tipo errado (`"abc"`) → 400 Bad Request. | ▶ corrigido (antes 500) | `handleNotReadable` | Teste de limite. |
| CI15 | Unicidade de e-mail é sensível a maiúsculas/minúsculas: `A@TESTE.COM` é aceito mesmo com `a@teste.com` cadastrado. O login exige a mesma grafia usada no cadastro. | ▶ em H2 e em PostgreSQL 16 (login com a grafia maiúscula e a senha da primeira empresa → 401) | `existsByEmail`/`findByEmail` derivados, sem `IgnoreCase` | Ambiguidade de requisito (A08). |
| CI16 | `@Email` aceita endereços sem domínio de topo (ex.: `x@y`). | ▶ | Hibernate Validator | Não esperar 400 para `x@y`. |
| CI17 | Valores de enum (corpo ou query) são sensíveis a maiúsculas: `ativa`, `alta` são rejeitados com 400. | ▶ (query); 🔎 (corpo, mesmo conversor Jackson padrão) | conversão padrão do Spring/Jackson | Usar sempre maiúsculas nos testes. |
