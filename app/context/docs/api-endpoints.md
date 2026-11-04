# Documentação da API REST

[← Índice](README.md)

- **Base URL (local):** `http://localhost:8080`
- **Formato:** JSON (`Content-Type: application/json`) nos corpos de requisição e resposta.
- **Autenticação:** `Authorization: Bearer <token>` em todas as rotas, exceto `register` e `login` (RN006).
- **Empresa:** nunca é enviada pelo cliente; vem do token (RN007).
- **Datas** (`LocalDateTime`): ▶ serializadas como texto ISO-8601 local, sem fuso, com fração de segundos de tamanho variável. Exemplos reais: `"2026-11-01T20:20:46.5522505"` (Windows/H2), `"2026-11-01T23:54:15.066529423"` (Docker/PostgreSQL). ▶ A precisão muda conforme a origem do valor: o mesmo `dataInicio` veio com 9 casas na resposta de iniciar (valor em memória) e com 6 na de finalizar (valor relido do banco, coluna `timestamp(6)`). ▶ No Docker, o relógio do container está em **UTC**, então os horários aparecem 3 h à frente do horário de Brasília (o front mostrou 23:56 às 20:56 locais). Comparar por presença/ordem, nunca por igualdade de texto ou com o relógio local.
- **Exemplos de resposta:** a **estrutura** é a dos DTOs e foi observada em execução (▶); os **valores** são ilustrativos.
- **Erros:** estrutura `ErrorResponse` descrita em [validacoes-e-erros.md](validacoes-e-erros.md). Resumo:

```json
{ "status": 400, "error": "Bad Request", "message": "<mensagem>", "timestamp": "2026-11-01T20:20:50.5568002", "path": "/api/..." }
```
Validação de campos acrescenta `"error": "Validation Failed"`, `"message": "Um ou mais campos são inválidos"` e `"fields": [{ "field": "...", "message": "..." }]`. Campos nulos são omitidos (`@JsonInclude(NON_NULL)`).

**Erros comuns a todos os endpoints autenticados** (não repetidos em cada seção):

| Situação | Código | `message` | Confiança |
|---|---|---|---|
| Sem token, esquema diferente de `Bearer`, token inválido | 401 | "Autenticação necessária: token ausente, inválido ou expirado" | ▶ |
| Token expirado ou de empresa removida | 401 | idem | 🔎 (mesmo caminho do token inválido) |
| Corpo ausente, JSON malformado, enum inválido no corpo, tipo errado, número > `Integer` | 400 | "Corpo da requisição ausente, mal formatado ou com valores inválidos" | ▶ |
| `{id}` não numérico | 400 | "Valor inválido para o parâmetro: id" | ▶ |
| Rota inexistente | 404 | "Recurso não encontrado" | ▶ |
| Método não suportado (ex.: `PUT /api/produtos/1`) | 405 | "Método HTTP não suportado para este recurso: PUT" | ▶ |
| `Content-Type` diferente de `application/json` em POST com corpo | 415 | "Content-Type não suportado; use application/json" | ▶ |
| Violação de restrição do banco | 409 | "Operação viola uma restrição de integridade dos dados" | ▶ (E01) |
| Exceção inesperada | 500 | "Erro interno do servidor" | ✅ |

## Resumo

| # | Método | Rota | Controller.método | Auth | Sucesso |
|---|---|---|---|---|---|
| E01 | POST | `/api/companies/register` | `CompanyController.register` | Público | 201 |
| E02 | POST | `/api/companies/login` | `CompanyController.login` | Público | 200 |
| E03 | POST | `/api/produtos` | `ProdutoController.criar` | JWT | 201 |
| E04 | GET | `/api/produtos` | `ProdutoController.listar` | JWT | 200 |
| E05 | DELETE | `/api/produtos/{id}` | `ProdutoController.deletar` | JWT | 204 |
| E06 | POST | `/api/maquinas` | `MaquinaController.criar` | JWT | 201 |
| E07 | GET | `/api/maquinas` | `MaquinaController.listar` | JWT | 200 |
| E08 | PATCH | `/api/maquinas/{id}/status?status=` | `MaquinaController.alterarStatus` | JWT | 200 |
| E09 | DELETE | `/api/maquinas/{id}` | `MaquinaController.deletar` | JWT | 204 |
| E10 | POST | `/api/ordens` | `OrdemDeProducaoController.criar` | JWT | 201 |
| E11 | GET | `/api/ordens` | `OrdemDeProducaoController.listar` | JWT | 200 |
| E12 | POST | `/api/ordens/{id}/iniciar` | `OrdemDeProducaoController.iniciar` | JWT | 200 |
| E13 | POST | `/api/ordens/{id}/finalizar` | `OrdemDeProducaoController.finalizar` | JWT | 200 |
| E14 | POST | `/api/ordens/{id}/cancelar` | `OrdemDeProducaoController.cancelar` | JWT | 200 |
| E15 | POST | `/api/falhas` | `FalhaMaquinaController.registrar` | JWT | 201 |
| E16 | GET | `/api/falhas` | `FalhaMaquinaController.listar` | JWT | 200 |
| E17 | GET | `/api/falhas/maquina/{maquinaId}` | `FalhaMaquinaController.listarPorMaquina` | JWT | 200 |
| E18 | PATCH | `/api/falhas/{id}/resolver` | `FalhaMaquinaController.resolver` | JWT | 200 |
| E19 | GET | `/api/dashboard` | `DashboardController.getDashboard` | JWT | 200 |

**Não existem:** consulta por ID (`GET /{id}`), atualização (`PUT`/`PATCH` de dados), paginação, ordenação, filtros por query (exceto `status` em E08), exclusão de ordens, falhas ou empresas, logout no servidor, *refresh token*.

---

## Empresas — `/api/companies`

### E01 — `POST /api/companies/register`
- **Objetivo:** cadastrar uma empresa (tenant).
- **Headers:** `Content-Type: application/json`.
- **Corpo** (`CompanyRegisterRequest`) — todos obrigatórios (RV01):

| Campo | Tipo | Validação |
|---|---|---|
| `name` | string | não vazio; máx. 255 |
| `cnpj` | string | não vazio; formato `XX.XXX.XXX/XXXX-XX` (dígitos verificadores **não** validados) |
| `email` | string | não vazio; e-mail válido (`x@y` é aceito ▶); máx. 255 |
| `phone` | string | não vazio (sem validação de formato); máx. 255 |
| `responsibleName` | string | não vazio; máx. 255 |
| `password` | string | não vazio; 6 a 72 caracteres |

```json
{
  "name": "Indústria ABC",
  "cnpj": "12.345.678/0001-99",
  "email": "contato@abc.com.br",
  "phone": "(35) 99999-9999",
  "responsibleName": "Maria Silva",
  "password": "<senha com 6+ caracteres>"
}
```
- **Regras:** RN001 (e-mail único, verificado primeiro), RN002 (CNPJ único), RN003 (hash BCrypt).
- **Service/repository:** `CompanyService.register` → `CompanyRepository.existsByEmail`, `existsByCnpj`, `save`.
- **Resposta 201** (`CompanyRegisterResponse`):
```json
{
  "id": 1,
  "name": "Indústria ABC",
  "cnpj": "12.345.678/0001-99",
  "email": "contato@abc.com.br",
  "phone": "(35) 99999-9999",
  "responsibleName": "Maria Silva",
  "createdAt": "2026-11-01T16:10:00.123456"
}
```
- **Erros:** 400 Validation Failed (RV01); 400 `"Email já cadastrado"`; 400 `"CNPJ já cadastrado"` (▶); 409 `"Operação viola uma restrição de integridade dos dados"` em cadastros simultâneos com o mesmo e-mail/CNPJ (▶ H2: 12 requisições paralelas → 1×201, 4×409, 7×400; PostgreSQL: 10 → 1×201, 3×400, 6×409; CI12).
- **Efeito no banco:** `INSERT` em `companies` (`created_at` preenchido em `@PrePersist`).
- **Observação:** a comparação de e-mail é sensível a maiúsculas/minúsculas: com `a@teste.com` cadastrado, `A@TESTE.COM` foi aceito como nova empresa (▶ em H2 e em PostgreSQL 16; ver CI15).

### E02 — `POST /api/companies/login`
- **Objetivo:** autenticar e obter o JWT.
- **Corpo** (`LoginRequest`): `email` (obrigatório, e-mail válido), `password` (obrigatório).
```json
{ "email": "contato@abc.com.br", "password": "<senha>" }
```
- **Regras:** RN004, RN005.
- **Service:** `CompanyService.login` → `CompanyRepository.findByEmail`, `PasswordEncoder.matches`, `JwtUtil.generateToken`.
- **Resposta 200** (`LoginResponse`):
```json
{ "token": "eyJhbGciOiJIUzI1NiJ9....", "companyId": 1, "companyName": "Indústria ABC", "email": "contato@abc.com.br" }
```
- **Erros:** 400 Validation Failed (RV02); **401** `"Email ou senha inválidos"` (e-mail inexistente ou senha incorreta; mesma resposta nos dois casos ▶).
- **Efeito no banco:** nenhum (somente leitura).

---

## Produtos — `/api/produtos`

### E03 — `POST /api/produtos`
- **Corpo** (`ProdutoRequest`): `nome` (string, obrigatório, máx. 255), `tempoProducaoUnitario` (inteiro ≥ 1, obrigatório). A unidade (minutos) é apenas uma convenção da interface; o backend não define unidade.
```json
{ "nome": "Parafuso M8", "tempoProducaoUnitario": 5 }
```
- **Service:** `ProdutoService.criar` → `CompanyRepository.findById`, `ProdutoRepository.save`.
- **Resposta 201** (`ProdutoResponse`):
```json
{ "id": 10, "nome": "Parafuso M8", "tempoProducaoUnitario": 5, "companyId": 1 }
```
- **Erros:** 400 Validation Failed (RV04); 404 `"Empresa não encontrada"` (só se a empresa sumir entre o filtro e o service).
- **Efeito no banco:** `INSERT` em `produtos`.

### E04 — `GET /api/produtos`
- **Service:** `ProdutoService.listar` → `ProdutoRepository.findByCompanyId`.
- **Resposta 200:** array de `ProdutoResponse` (pode ser `[]`). Ordem não definida explicitamente.
- **Efeito no banco:** nenhum.

### E05 — `DELETE /api/produtos/{id}`
- **Parâmetro de rota:** `id` (Long).
- **Regras:** RN007, RN011.
- **Service:** `ProdutoService.deletar` → `ProdutoRepository.findByIdAndCompanyId`, `OrdemDeProducaoRepository.existsByProdutoIdAndCompanyId`, `ProdutoRepository.delete`.
- **Resposta 204** sem corpo.
- **Erros:** 404 `"Produto não encontrado"`; 400 `"Não é possível excluir produto com ordens vinculadas"`.
- **Efeito no banco:** `DELETE` em `produtos`.

---

## Máquinas — `/api/maquinas`

### E06 — `POST /api/maquinas`
- **Corpo** (`MaquinaRequest`):

| Campo | Tipo | Obrigatório | Validação |
|---|---|---|---|
| `nome` | string | sim | não vazio; máx. 255 |
| `tipo` | string | sim | não vazio; máx. 255 |
| `capacidadePorHora` | inteiro | sim | ≥ 1 |
| `status` | enum `ATIVA`/`INATIVA`/`MANUTENCAO` | não | padrão `ATIVA` |

```json
{ "nome": "Torno CNC 01", "tipo": "Usinagem", "capacidadePorHora": 120, "status": "ATIVA" }
```
- **Regras:** RN008. Campos extras (ex.: `companyId`, enviado pelo frontend) são ignorados.
- **Service:** `MaquinaService.criar` → `CompanyRepository.findById`, `MaquinaRepository.save`.
- **Resposta 201** (`MaquinaResponse`):
```json
{ "id": 5, "nome": "Torno CNC 01", "tipo": "Usinagem", "status": "ATIVA", "capacidadePorHora": 120, "companyId": 1 }
```
- **Erros:** 400 Validation Failed (RV03); 400 `"Corpo da requisição ausente, mal formatado ou com valores inválidos"` se `status` não for um valor do enum (▶ `"QUEBRADA"`).
- **Efeito no banco:** `INSERT` em `maquinas` (`status_anterior_manutencao = NULL`).

### E07 — `GET /api/maquinas`
- **Service:** `MaquinaService.listar` → `MaquinaRepository.findByCompanyId`.
- **Resposta 200:** array de `MaquinaResponse`. O campo `statusAnteriorManutencao` **não** é exposto.

### E08 — `PATCH /api/maquinas/{id}/status?status={StatusMaquina}`
- **Parâmetro de rota:** `id` (Long). **Query (obrigatório):** `status` = `ATIVA` | `INATIVA` | `MANUTENCAO` (sensível a maiúsculas). Sem corpo.
- **Regras:** RN007, RN009.
- **Service:** `MaquinaService.alterarStatus` → `MaquinaRepository.findByIdAndCompanyId`, `save`.
- **Resposta 200:** `MaquinaResponse` com o novo status.
- **Erros:** 404 `"Máquina não encontrada"` (▶); 400 `"Parâmetro obrigatório ausente: status"` sem `?status` (▶); 400 `"Valor inválido para o parâmetro: status"` para `XYZ` ou `ativa` (▶). A mensagem `"Status não pode ser nulo"` do service continua inalcançável via HTTP (o binding falha antes).
- **Efeito no banco:** `UPDATE maquinas SET status`. Não mexe em `status_anterior_manutencao` nem em falhas/ordens.

### E09 — `DELETE /api/maquinas/{id}`
- **Regras:** RN007, RN010.
- **Service:** `MaquinaService.deletar` → `findByIdAndCompanyId`, `FalhaMaquinaRepository.existsByMaquinaIdAndCompanyId`, `OrdemDeProducaoRepository.existsByMaquinaIdAndCompanyId`, `delete`.
- **Resposta 204.**
- **Erros:** 404 `"Máquina não encontrada"`; 400 `"Não é possível excluir máquina com falhas ou ordens vinculadas"` (▶ máquina com ordem cancelada e falha resolvida).
- **Efeito no banco:** `DELETE` em `maquinas`.

---

## Ordens de produção — `/api/ordens`

### E10 — `POST /api/ordens`
- **Corpo** (`OrdemRequest`): `produtoId` (Long, obrigatório), `maquinaId` (Long, obrigatório), `quantidade` (inteiro ≥ 1, obrigatório).
```json
{ "produtoId": 10, "maquinaId": 5, "quantidade": 500 }
```
- **Pré-requisitos:** produto e máquina cadastrados na mesma empresa; máquina não `INATIVA`.
- **Regras:** RN007, RN012, RN013.
- **Service:** `OrdemDeProducaoService.criar` (`@Transactional`) → `CompanyRepository.findById`, `ProdutoRepository.findByIdAndCompanyId`, `MaquinaRepository.findByIdAndCompanyId`, `OrdemDeProducaoRepository.save`.
- **Resposta 201** (`OrdemResponse`):
```json
{
  "id": 100, "produtoId": 10, "produtoNome": "Parafuso M8",
  "maquinaId": 5, "maquinaNome": "Torno CNC 01",
  "quantidade": 500, "status": "PENDENTE",
  "dataInicio": null, "dataFim": null, "companyId": 1
}
```
- **Erros:** 400 Validation Failed (RV05); 404 `"Produto não encontrado nesta empresa"` (▶ também quando produto **e** máquina não existem); 404 `"Máquina não encontrada nesta empresa"`; 400 `"Máquina está inativa e não pode receber ordens"` (▶).
- **Efeito no banco:** `INSERT` em `ordens_producao`.

### E11 — `GET /api/ordens`
- **Service:** `OrdemDeProducaoService.listar` → `findByCompanyId`.
- **Resposta 200:** array de `OrdemResponse` (todas as situações, inclusive `CANCELADA`).

### E12 — `POST /api/ordens/{id}/iniciar`
- **Sem corpo.** **Regras:** RN014, RN015.
- **Resposta 200:** `OrdemResponse` com `status: "EM_PRODUCAO"` e `dataInicio` preenchida.
- **Erros:** 404 `"Ordem não encontrada"`; 400 `"Apenas ordens PENDENTES podem ser iniciadas"`; 400 `"Máquina em manutenção, não é possível iniciar a ordem"`.
- **Efeito no banco:** `UPDATE ordens_producao SET status, data_inicio`.

### E13 — `POST /api/ordens/{id}/finalizar`
- **Sem corpo.** **Regra:** RN016.
- **Resposta 200:** `status: "FINALIZADA"`, `dataFim` preenchida.
- **Erros:** 404 `"Ordem não encontrada"`; 400 `"Apenas ordens EM_PRODUCAO podem ser finalizadas"`.
- **Efeito no banco:** `UPDATE ... status, data_fim`. Passa a contar em `totalUnidadesProduzidas` e `topMaquinas`.

### E14 — `POST /api/ordens/{id}/cancelar`
- **Sem corpo.** **Regra:** RN017.
- **Resposta 200:** `status: "CANCELADA"`, `dataFim` preenchida.
- **Erros:** 404 `"Ordem não encontrada"`; 400 `"Apenas ordens PENDENTES podem ser canceladas"` (▶ cancelar duas vezes).
- **Efeito no banco:** `UPDATE ... status, data_fim`.

---

## Falhas de máquina — `/api/falhas`

### E15 — `POST /api/falhas`
- **Corpo** (`FalhaMaquinaRequest`): `maquinaId` (Long, obrigatório), `descricao` (string não vazia, máx. 500), `severidade` (enum `BAIXA`/`MEDIA`/`ALTA`/`CRITICA`, obrigatório).
```json
{ "maquinaId": 5, "descricao": "Motor superaquecendo", "severidade": "ALTA" }
```
- **Regras:** RN007, RN018.
- **Service:** `FalhaMaquinaService.registrar` (`@Transactional`) → `CompanyRepository.findById`, `MaquinaRepository.findByIdAndCompanyId`, `FalhaMaquinaRepository.save`, `MaquinaRepository.save`.
- **Resposta 201** (`FalhaMaquinaResponse`):
```json
{
  "id": 7, "descricao": "Motor superaquecendo", "severidade": "ALTA", "status": "ABERTA",
  "dataAbertura": "2026-11-01T16:10:00.123456", "dataResolucao": null,
  "maquinaId": 5, "maquinaNome": "Torno CNC 01", "companyId": 1
}
```
- **Erros:** 400 Validation Failed (RV06; ▶ descrição com 501 caracteres); 400 Bad Request para severidade fora do enum (▶ `"URGENTE"`); 404 `"Máquina não encontrada"`; 404 `"Empresa não encontrada"`.
- **Efeito no banco:** `INSERT` em `falhas_maquina`; `UPDATE maquinas SET status = 'MANUTENCAO'` (e `status_anterior_manutencao`, se a máquina não estava em manutenção). Transação única.

### E16 — `GET /api/falhas`
- **Service:** `FalhaMaquinaService.listar` → `findByCompanyId`.
- **Resposta 200:** array de `FalhaMaquinaResponse` (abertas e resolvidas).

### E17 — `GET /api/falhas/maquina/{maquinaId}`
- **Service:** `listarPorMaquina` → `findByMaquinaIdAndCompanyId`.
- **Resposta 200:** array (histórico da máquina). Máquina inexistente ou de outra empresa → `[]` (CI06).
- **Observação:** o frontend não chama este endpoint (filtra no cliente), embora `listFalhasByMaquina` exista em `services/falhas.ts`.

### E18 — `PATCH /api/falhas/{id}/resolver`
- **Sem corpo.** **Regras:** RN019, RN021.
- **Service:** `resolver` (`@Transactional`) → `findByIdAndCompanyId`, `save`, `existsByMaquinaIdAndStatus(maquinaId, ABERTA)`, `MaquinaRepository.save` (condicional).
- **Resposta 200:** `FalhaMaquinaResponse` com `status: "RESOLVIDA"` e `dataResolucao`.
- **Erros:** 404 `"Falha não encontrada"`; 400 `"Falha já está resolvida"` (▶; nenhuma alteração em falha ou máquina).
- **Efeito no banco:** somente se a falha estava `ABERTA`: `UPDATE falhas_maquina`; se não restarem falhas abertas na máquina, `UPDATE maquinas SET status = <anterior ou ATIVA>, status_anterior_manutencao = NULL`.

---

## Dashboard — `/api/dashboard`

### E19 — `GET /api/dashboard`
- **Regra:** RN020. Sem parâmetros (não há filtro de período, embora exista `DashboardRequest`).
- **Service:** `DashboardService.getDashboard` (`@Transactional(readOnly = true)`) → contagens em `MaquinaRepository`, `ProdutoRepository`, `OrdemDeProducaoRepository` e consultas JPQL de soma e de finalizadas com máquina.
- **Resposta 200** (`DashboardResponse`):
```json
{
  "request": null,
  "totalMaquinas": 3, "maquinasAtivas": 1, "maquinasInativas": 1, "maquinasEmManutencao": 1,
  "totalProdutos": 2,
  "totalOrdens": 5, "ordensPendentes": 1, "ordensEmProducao": 1, "ordensFinalizada": 2,
  "totalUnidadesProduzidas": 700, "totalUnidadesEmAberto": 300,
  "topMaquinas": [
    { "maquinaId": 5, "maquinaNome": "Torno CNC 01", "ordensFinalizadas": 2, "unidadesProduzidas": 700 }
  ]
}
```
- **Efeito no banco:** nenhum.

---

## Relações entre endpoints

### Dependências de dados

```
E01 register ─► E02 login ─► token
                               │
             ┌─────────────────┼──────────────────────┐
             ▼                 ▼                      ▼
        E03 produto       E06 máquina            E19 dashboard (isolado)
             │            │        │
             └────┬───────┘        └──► E15 falha ─► E18 resolver
                  ▼                        │
            E10 ordem ─► E12 iniciar ─► E13 finalizar
                  └────► E14 cancelar
```

| Endpoint | Depende de dados prévios | Pode ser usado isoladamente (com token) |
|---|---|---|
| E01 | — | Sim (público) |
| E02 | empresa cadastrada (E01) | Sim (público) |
| E03, E06 | token | Sim |
| E04, E07, E11, E16, E19 | token | Sim (retornam `[]` ou zeros) |
| E05 | produto existente | Não |
| E08, E09 | máquina existente | Não |
| E10 | produto + máquina não inativa | Não |
| E12 | ordem `PENDENTE` + máquina ≠ `MANUTENCAO` | Não |
| E13 | ordem `EM_PRODUCAO` (E12) | Não |
| E14 | ordem `PENDENTE` | Não |
| E15 | máquina existente | Não |
| E17 | token (máquina opcional) | Sim |
| E18 | falha `ABERTA` existente (E15) | Não |

### Fluxos que exigem chamadas em sequência
1. **Ciclo completo de produção:** E01 → E02 → E03 → E06 → E10 → E12 → E13 → E19.
2. **Cancelamento:** … → E10 → E14.
3. **Falha bloqueando produção:** E06 → E03 → E10 → E15 → E12 (400 manutenção) → E18 → E12 (200).
4. **Exclusão bloqueada:** E06 → E15 (ou E10) → E09 (400).
5. **Resolução única:** E15 → E18 (200) → E18 de novo (400 "Falha já está resolvida").
6. **Isolamento:** empresa A cria recursos; empresa B (outro token) tenta E05/E08/E09/E10/E12/E15/E18 com IDs de A → 404.

### Efeitos colaterais entre recursos
- E15 altera a **máquina** (`status`, `statusAnteriorManutencao`).
- E18 pode alterar a **máquina**.
- E08 altera as condições de E10 (`INATIVA`) e E12 (`MANUTENCAO`).
- E10–E14 alteram os números de E19.
- E10 e E15 tornam E09 impossível; E10 torna E05 impossível — de forma permanente, pois não há exclusão de ordens/falhas.

### Integrações externas
Nenhuma além do PostgreSQL.
