# Fluxos do sistema

[← Índice](README.md)

Cada fluxo descreve: ação do usuário → requisições → componentes → processamento no backend → alterações no banco → resposta → resultado na tela. Fluxos alternativos (A) e de erro (X) aparecem ao final de cada um.

---

## FL01 — Cadastro de empresa e primeiro acesso

| Passo | Detalhe |
|---|---|
| Ação inicial | Usuário abre `/register`, preenche os dados, marca "Termos de Uso" e clica em "Concluir cadastro". |
| Front | `Register.handleSubmit`: verifica termos, CNPJ com 14 dígitos e dígitos verificadores; `registerCompany` monta o corpo com `formatCnpj`. |
| Requisição | `POST /api/companies/register` |
| Backend | `@Valid` (RV01) → `CompanyService.register`: RN001 → RN002 → BCrypt → `save`. |
| Banco | `INSERT companies` (`created_at`). |
| Resposta | 201 `CompanyRegisterResponse`. |
| Tela | Redireciona para `/login` com "Cadastro concluído. Faça login com seu e-mail e senha." |

- **A1:** usuário já autenticado acessando `/register` → `GuestRoute` redireciona para `/dashboard`.
- **X1:** termos não aceitos / CNPJ inválido → erro exibido no front, **nenhuma requisição**.
- **X2:** telefone vazio → bloqueado pelo `required` do formulário (nenhuma requisição); via API → 400 Validation Failed "Telefone é obrigatório".
- **X3:** e-mail ou CNPJ duplicado → 400 → front exibe a mensagem do backend. Em cadastros simultâneos, a requisição perdedora pode receber 409 (CI12).
- **X4:** backend fora do ar → "Não foi possível conectar ao servidor…" (`getRegisterErrorMessage`).

## FL02 — Login e navegação protegida

| Passo | Detalhe |
|---|---|
| Ação inicial | Usuário informa e-mail e senha em `/login`. |
| Requisição | `POST /api/companies/login` |
| Backend | RV02 → `CompanyService.login` (RN004) → `JwtUtil.generateToken` (RN005). |
| Banco | Apenas leitura. |
| Resposta | 200 `{ token, companyId, companyName, email }`. |
| Tela | `saveAuthSession` → navega para a rota que originou o redirecionamento (`location.state.from`) ou `/dashboard`. |

Requisições seguintes: interceptor adiciona `Authorization: Bearer`; `JwtAuthFilter` autentica; services usam `companyId`.

- **A1:** acesso direto a rota protegida sem token → `ProtectedRoute` → `/login` (guarda origem).
- **A2:** "Sair" → `clearAuthSession` → `/login` (token não é invalidado no servidor).
- **X1:** senha errada ou e-mail inexistente → 401 "Email ou senha inválidos" → formulário exibe "E-mail ou senha incorretos." (`getLoginErrorMessage`).
- **X2:** token expirado ou inválido durante o uso → backend 401 (▶ para token inválido; 🔎 para expirado) → interceptor de `api.ts` limpa a sessão e redireciona para `/login`. ▶ Verificado no navegador (front no Docker, porta 5174): com o `authToken` trocado por um valor inválido, abrir `/dashboard` levou a `/login` e esvaziou `authToken` e `companyName` no `localStorage`.

## FL03 — Preparação de dados (pré-condição para testes de produção)

1. `POST /api/companies/register` → 201
2. `POST /api/companies/login` → token
3. `POST /api/produtos` `{ "nome": "Parafuso M8", "tempoProducaoUnitario": 5 }` → 201 (guardar `id`)
4. `POST /api/maquinas` `{ "nome": "Torno CNC 01", "tipo": "Usinagem", "capacidadePorHora": 120 }` → 201 `status: ATIVA` (guardar `id`)

Telas equivalentes: `/products/new` e `/machines/new`.

## FL04 — Ciclo de vida completo de uma ordem

| Passo | Ação / Requisição | Backend | Banco | Resposta / Tela |
|---|---|---|---|---|
| 1 | `/orders/new` → selecionar produto, máquina, quantidade → `POST /api/ordens` | RV05, RN012, RN013 | `INSERT ordens_producao (PENDENTE)` | 201; redireciona para `/orders` |
| 2 | "Iniciar produção" → `POST /api/ordens/{id}/iniciar` | RN014, RN015 | `status=EM_PRODUCAO, data_inicio` | 200; linha atualizada |
| 3 | "Finalizar" → `POST /api/ordens/{id}/finalizar` | RN016 | `status=FINALIZADA, data_fim` | 200; linha atualizada |
| 4 | `/dashboard` → `GET /api/dashboard` | RN020 | leitura | `ordensFinalizada`, `totalUnidadesProduzidas` e `topMaquinas` refletem a ordem |

- **A1 (cancelamento):** no passo 2, "Cancelar" → `ConfirmDialog` → `POST /api/ordens/{id}/cancelar` → 200 `CANCELADA`, `data_fim` preenchida.
- **A2:** máquina em `MANUTENCAO` no passo 1 → ordem criada normalmente (RN013 só bloqueia `INATIVA`).
- **X1:** máquina `INATIVA` → front nem lista a máquina; via API → 400 "Máquina está inativa e não pode receber ordens".
- **X2:** passo 2 com máquina em `MANUTENCAO` → botão desabilitado no front; via API → 400 "Máquina em manutenção, não é possível iniciar a ordem".
- **X3:** iniciar ordem que não está `PENDENTE` → 400 "Apenas ordens PENDENTES podem ser iniciadas".
- **X4:** finalizar ordem `PENDENTE` → 400 "Apenas ordens EM_PRODUCAO podem ser finalizadas".
- **X5:** cancelar ordem que não está `PENDENTE` → o botão não aparece no front; via API → 400 "Apenas ordens PENDENTES podem ser canceladas" (se a ordem mudou de status por outro caminho e o usuário confirma o cancelamento na tela, aparece "Só é possível cancelar ordens pendentes.", o diálogo fecha e a lista é recarregada ▶).
- **X6:** produto/máquina de outra empresa → 404.

## FL05 — Falha de máquina e retorno à operação

| Passo | Ação / Requisição | Backend | Banco | Resultado |
|---|---|---|---|---|
| 1 | Em `/machines`, "Registrar falha" → `/falhas?maquinaId={id}` | — | — | Formulário com a máquina pré-selecionada |
| 2 | Preencher descrição/severidade → `POST /api/falhas` | RV06, RN018 | `INSERT falhas_maquina (ABERTA)`; `maquinas.status=MANUTENCAO`, `status_anterior_manutencao=<anterior>` | 201; listas recarregadas; máquina aparece como "Manutenção" |
| 3 | Tentar iniciar ordem `PENDENTE` dessa máquina | RN015 | — | 400 / botão desabilitado |
| 4 | "Resolver" → `PATCH /api/falhas/{id}/resolver` | RN019 | `falhas_maquina.status=RESOLVIDA, data_resolucao`; se não há outra `ABERTA`: `maquinas.status=<anterior ou ATIVA>`, anterior = `NULL` | 200; mensagem de sucesso por 5 s |
| 5 | Iniciar a ordem novamente | RN014/RN015 | `EM_PRODUCAO` | 200 |

- **A1 (duas falhas):** registrar F1 e F2 → resolver F1 → máquina continua `MANUTENCAO` → resolver F2 → máquina volta ao status anterior a F1.
- **A2 (máquina inativa):** máquina `INATIVA` + falha → `MANUTENCAO` (anterior `INATIVA`) → resolver → volta para `INATIVA`.
- **A3 (manutenção manual):** máquina posta em `MANUTENCAO` via PATCH e depois falha registrada → anterior fica `NULL` → ao resolver vai para `ATIVA`.
- **X1:** máquina inexistente ou de outra empresa → 404 "Máquina não encontrada".
- **X2:** descrição vazia → bloqueado no front; via API → 400 "Descrição da falha é obrigatória".
- **X3:** resolver falha inexistente → 404 "Falha não encontrada".
- **X4:** resolver falha já `RESOLVIDA` → o front não exibe o botão; via API → 400 "Falha já está resolvida" (RN021 ▶), sem alterar a falha nem a máquina.

## FL06 — Alteração manual de status da máquina

| Passo | Detalhe |
|---|---|
| Ação | Em `/machines`, "Editar" → escolher status → "Salvar". Se o status não mudou, o modal só fecha (sem requisição). |
| Requisição | `PATCH /api/maquinas/{id}/status?status=INATIVA` |
| Backend | RN007, RN009 |
| Banco | `UPDATE maquinas SET status` |
| Resposta / Tela | 200 `MaquinaResponse`; linha substituída na lista. |

- **X1:** máquina de outra empresa → 404.
- **X2:** status ausente → 400 "Parâmetro obrigatório ausente: status"; status inválido → 400 "Valor inválido para o parâmetro: status" (somente via API ▶).
- **Efeitos:** `INATIVA` passa a bloquear novas ordens (RN013), mas não o início de ordens já criadas (CI09); `ATIVA` com falha aberta é aceito (CI08).

## FL07 — Exclusão de produto e de máquina

| Passo | Detalhe |
|---|---|
| Ação | "Excluir" na lista → `ConfirmDialog` → confirmar. |
| Requisição | `DELETE /api/produtos/{id}` ou `DELETE /api/maquinas/{id}` |
| Backend | RN010 / RN011 (pertencimento verificado antes dos vínculos). |
| Banco | `DELETE` (somente sem vínculos). |
| Resposta / Tela | 204; item removido da lista local. |

- **X1:** produto com qualquer ordem (inclusive cancelada) → 400 "Não é possível excluir produto com ordens vinculadas".
- **X2:** máquina com qualquer falha ou ordem → 400 "Não é possível excluir máquina com falhas ou ordens vinculadas".
- **X3:** ID inexistente/de outra empresa → 404.

## FL08 — Isolamento entre empresas

1. Empresa A (token A) cria produto, máquina, ordem e falha.
2. Empresa B (token B) chama `GET` de produtos, máquinas, ordens e falhas → listas **sem** os itens de A.
3. B chama com IDs de A: `DELETE /api/produtos/{idA}`, `PATCH /api/maquinas/{idA}/status`, `DELETE /api/maquinas/{idA}`, `POST /api/ordens` (com produto/máquina de A), `POST /api/ordens/{idA}/iniciar|finalizar|cancelar`, `POST /api/falhas` (máquina de A), `PATCH /api/falhas/{idA}/resolver` → todos **404**; nenhum dado de A muda.
4. B chama `GET /api/falhas/maquina/{maquinaA}` → **200 `[]`** (CI06).
5. B chama `GET /api/dashboard` → números apenas de B.

## FL09 — Dashboard

| Passo | Detalhe |
|---|---|
| Ação | Após login ou ao voltar para a aba. |
| Requisição | `GET /api/dashboard` |
| Backend | 4 contagens de máquinas, 1 de produtos, 4 de ordens, 2 somas, 1 consulta de finalizadas com `JOIN FETCH` e agrupamento em memória. |
| Banco | Somente leitura. |
| Tela | Cartões e gráficos; erro exibido em alerta. Sem dados → tudo zerado e ranking vazio. |
