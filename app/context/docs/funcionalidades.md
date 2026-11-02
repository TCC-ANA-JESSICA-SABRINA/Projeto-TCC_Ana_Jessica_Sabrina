# Mapeamento de funcionalidades

[← Índice](README.md)

Caminhos abreviados: backend = `javal-backend/production-system/src/main/java/com/industrial/productionsystem/`; frontend = `javal-frontend/src/`.

| ID | Funcionalidade | Endpoints | Regras |
|---|---|---|---|
| F01 | Cadastro de empresa | E01 | RN001–RN003, RV01 |
| F02 | Login e sessão | E02 | RN004–RN006, RV02 |
| F03 | Controle de acesso e isolamento multiempresa (transversal) | todos | RN006, RN007 |
| F04 | Gestão de produtos | E03–E05 | RN007, RN011, RV04 |
| F05 | Gestão de máquinas | E06–E09 | RN007–RN010, RV03 |
| F06 | Ordens de produção | E10–E14 | RN007, RN012–RN017, RV05 |
| F07 | Falhas de máquina | E15–E18 | RN007, RN018, RN019, RN021, RV06 |
| F08 | Dashboard | E19 | RN020 |

---

## F01 — Cadastro de empresa
- **Objetivo:** criar a conta (tenant) de uma indústria.
- **Funcionamento:** o usuário preenche o formulário; o frontend valida e mascara os dados e envia ao backend, que valida formato, verifica duplicidade, criptografa a senha e grava.
- **Fluxo:** `/register` → `Register.handleSubmit` → `services/companies.registerCompany` (`buildCompanyRegisterRequest` mapeia `companyName→name`, `responsible→responsibleName`, aplica `formatCnpj`) → `POST /api/companies/register` → `CompanyController.register` → `CompanyService.register` → `CompanyRepository` → 201 → redireciona para `/login` com mensagem "Cadastro concluído…".
- **Frontend:** `pages/Register.tsx`, `components/AuthLayout.tsx`, `lib/validation.ts` (`maskCnpjInput`, `maskPhoneInput`, `isValidCnpj`, `normalizeCnpj`), `lib/registerErrors.ts` (`getRegisterErrorMessage`).
- **Backend:** `CompanyController.register`, `CompanyService.register`, `CompanyRepository`, `Company`, `CompanyRegisterRequest/Response`.
- **Tabela:** `companies`.
- **Validações:**
  - *Frontend:* aceite dos termos (só no front), CNPJ com 14 dígitos e dígitos verificadores válidos, `required` em todos os campos (nome, CNPJ, e-mail, telefone, responsável, senha), `minLength=6` na senha.
  - *Backend:* RV01.
- **Regras:** RN001, RN002, RN003.
- **Erros:** "Email já cadastrado", "CNPJ já cadastrado" (400); mensagens de campo de RV01 (400); 409 em cadastro concorrente (CI12). O frontend junta as mensagens de `fields[]`.
- **Dependências:** nenhuma; é pré-requisito de todas as demais.

## F02 — Login e sessão
- **Objetivo:** autenticar a empresa e manter a sessão no navegador.
- **Funcionamento:** credenciais → JWT; o frontend guarda o token e dados da empresa no `localStorage`; o botão "Sair" (`AppLayout`) apenas limpa o `localStorage` (não há logout no servidor; o token continua válido até expirar).
- **Fluxo:** `/login` → `Login.handleSubmit` → `loginCompany` (faz `trim` no e-mail) → `POST /api/companies/login` → `CompanyService.login` → `JwtUtil.generateToken` → 200 → `saveAuthSession` → navega para a rota de origem ou `/dashboard`.
- **Frontend:** `pages/Login.tsx`, `lib/auth.ts`, `lib/api.ts` (interceptors), `components/GuestRoute.tsx`, `components/ProtectedRoute.tsx`, `components/AppLayout.tsx`.
- **Backend:** `CompanyController.login`, `CompanyService.login`, `JwtUtil`, `CompanyRepository.findByEmail`.
- **Validações:** front: `type=email`, `required`, `minLength=6`; back: RV02.
- **Regras:** RN004, RN005.
- **Erros:** 401 "Email ou senha inválidos" (▶). O front converte o 401 em "E-mail ou senha incorretos." (`getLoginErrorMessage`); o interceptor de `api.ts` não faz logout nesse caso porque o login é rota pública.
- **Dependências:** F01.

## F03 — Controle de acesso e isolamento multiempresa
- **Objetivo:** garantir que só empresas autenticadas acessem a API e que cada uma veja apenas seus dados.
- **Funcionamento:** `JwtAuthFilter` autentica pelo token; `SecurityConfig` exige autenticação e responde 401 em JSON quando ela falta; services filtram tudo pelo `companyId` do `CompanyPrincipal`. No front, o interceptor de resposta limpa a sessão e leva a `/login` ao receber 401 fora das rotas públicas.
- **Componentes:** backend `config/SecurityConfig`, `security/*`; frontend `ProtectedRoute`, `GuestRoute`, interceptors em `lib/api.ts`.
- **Regras:** RN006, RN007.
- **Erros:** sem token / token inválido → 401 "Autenticação necessária: token ausente, inválido ou expirado" (▶); recurso de outra empresa → 404.
- **Dependências:** F02; afeta todas as funcionalidades F04–F08.

## F04 — Gestão de produtos
- **Objetivo:** manter o catálogo de produtos fabricados.
- **Operações:** cadastrar (E03), listar (E04), excluir (E05). Não há edição.
- **Fluxo (cadastro):** `/products/new` → `ProductNew.handleSubmit` (valida inteiro ≥ 1 e nome não vazio) → `createProduto` (`trim` no nome) → E03 → mensagem de sucesso e redirecionamento para `/products` após 1,2 s.
- **Fluxo (lista/exclusão):** `/products` → `ProductsList` carrega com `listProdutos`; busca por nome no cliente; "Excluir" abre `ConfirmDialog` → `deleteProduto` → E05 → remove da lista local.
- **Frontend:** `pages/ProductNew.tsx`, `pages/ProductsList.tsx`, `services/produtos.ts`, `components/ConfirmDialog.tsx`.
- **Backend:** `ProdutoController`, `ProdutoService`, `ProdutoRepository`, `OrdemDeProducaoRepository.existsByProdutoIdAndCompanyId`.
- **Tabela:** `produtos` (consulta `ordens_producao` na exclusão).
- **Validações:** RV04; front exige inteiro ≥ 1 (rotulado "minutos").
- **Regras:** RN007, RN011.
- **Erros:** "Produto não encontrado" (404); "Não é possível excluir produto com ordens vinculadas" (400).
- **Dependências:** F02. É pré-requisito de F06.

## F05 — Gestão de máquinas
- **Objetivo:** manter o parque de equipamentos e seu estado operacional.
- **Operações:** cadastrar (E06), listar (E07), alterar status (E08), excluir (E09). Edição limitada ao status (o modal informa "Por enquanto só o status pode ser alterado").
- **Fluxo (cadastro):** `/machines/new` → `Machines.handleSubmit` (capacidade > 0) → `createMachine` (exige sessão em `localStorage`; inclui `companyId` no corpo, ignorado pelo backend) → E06 → redireciona para `/machines`.
- **Fluxo (lista):** `MachinesList` → `listMachines`; cards com total, ativas e "com alertas" (`MANUTENCAO` + `INATIVA`); busca por nome/tipo; "Editar" → modal de status → `updateMachineStatus` (PATCH com `?status=`) → E08; "Registrar falha" → `/falhas?maquinaId={id}`; "Excluir" → `ConfirmDialog` → E09.
- **Frontend:** `pages/Machines.tsx`, `pages/MachinesList.tsx`, `services/machines.ts`, `components/MachineStatusBadge.tsx`.
- **Backend:** `MaquinaController`, `MaquinaService`, `MaquinaRepository`, `FalhaMaquinaRepository`, `OrdemDeProducaoRepository`.
- **Tabela:** `maquinas` (consulta `falhas_maquina` e `ordens_producao` na exclusão).
- **Validações:** RV03.
- **Regras:** RN007, RN008, RN009, RN010; comportamentos CI02 (status ausente/inválido → 400), CI08.
- **Erros:** "Máquina não encontrada" (404); "Não é possível excluir máquina com falhas ou ordens vinculadas" (400).
- **Dependências:** F02. O status influencia F06 (RN013, RN015) e é alterado por F07 (RN018, RN019).

## F06 — Ordens de produção
- **Objetivo:** planejar e acompanhar a produção de um produto em uma máquina.
- **Operações:** criar (E10), listar (E11), iniciar (E12), finalizar (E13), cancelar (E14).
- **Fluxo (criação):** `/orders/new` → `OrderNew` carrega produtos e máquinas em paralelo; o select de máquinas **oculta `INATIVA`** e marca `MANUTENCAO` com "(manutenção — ordem pode ser criada, não iniciada)"; valida IDs e quantidade inteira ≥ 1 → `createOrder` → E10 → redireciona para `/orders`.
- **Fluxo (acompanhamento):** `/orders` → `Orders` carrega ordens e máquinas; filtros por status e busca (produto, máquina, ID) no cliente.
  - "Iniciar produção" (só `PENDENTE`; desabilitado se a máquina estiver em `MANUTENCAO`) → E12.
  - "Finalizar" (só `EM_PRODUCAO`) → E13.
  - "Cancelar" (exibido apenas para `PENDENTE`, como exige RN017) → `ConfirmDialog` → E14.
- **Frontend:** `pages/OrderNew.tsx`, `pages/Orders.tsx`, `services/orders.ts`, `components/OrderStatusBadge.tsx`, `lib/registerErrors.getOrdemErrorMessage`, `lib/formatters.formatDateTime`.
- **Backend:** `OrdemDeProducaoController`, `OrdemDeProducaoService`, `OrdemDeProducaoRepository`, `ProdutoRepository`, `MaquinaRepository`, `CompanyRepository`.
- **Tabela:** `ordens_producao` (lê `produtos`, `maquinas`).
- **Validações:** RV05.
- **Regras:** RN007, RN012–RN017; comportamentos CI07, CI09, CI10.
- **Erros:** ver E10–E14 em [api-endpoints.md](api-endpoints.md). `getOrdemErrorMessage` reescreve mensagens por palavra-chave; cada erro de ordem (inativa, manutenção, iniciar, finalizar, cancelar) recebe a mensagem correspondente (ver [validacoes-e-erros.md](validacoes-e-erros.md)).
- **Dependências:** F04 (produto) e F05 (máquina). Afeta F08 e impede exclusões em F04/F05.

## F07 — Falhas de máquina
- **Objetivo:** registrar ocorrências, manter histórico e controlar automaticamente o estado de manutenção da máquina.
- **Operações:** registrar (E15), listar todas (E16), listar por máquina (E17, não usado pela UI), resolver (E18).
- **Fluxo:** `/falhas` (opcionalmente `?maquinaId=` vindo da lista de máquinas, que pré-seleciona o formulário e o filtro) → `Falhas` carrega máquinas e falhas → formulário (máquina, severidade padrão `MEDIA`, descrição) → `createFalha` (`trim` na descrição) → E15 → recarrega listas → mensagem "Falha registrada. A máquina foi colocada em manutenção…". Na tabela (ordenada por `dataAbertura` decrescente, filtro por máquina no cliente), "Resolver" (só `ABERTA`) → `ConfirmDialog` → `resolveFalha` → E18 → recarrega.
- **Frontend:** `pages/Falhas.tsx`, `services/falhas.ts`, `services/machines.ts`.
- **Backend:** `FalhaMaquinaController`, `FalhaMaquinaService`, `FalhaMaquinaRepository`, `MaquinaRepository`, `CompanyRepository`.
- **Tabelas:** `falhas_maquina`, `maquinas` (atualizada).
- **Validações:** RV06; front exige máquina e descrição não vazia.
- **Regras:** RN007, RN018, RN019, RN021; comportamentos CI06, CI11.
- **Erros:** "Máquina não encontrada", "Empresa não encontrada", "Falha não encontrada" (404); "Falha já está resolvida" (400); descrição > 500 caracteres (400 Validation Failed).
- **Dependências:** F05. Afeta F05 (status) e F06 (bloqueio de início) e impede exclusão de máquina.

## F08 — Dashboard
- **Objetivo:** visão consolidada da operação da empresa.
- **Fluxo:** `/dashboard` → `Dashboard.load("full")` → `getDashboard` (garante `topMaquinas` como array) → E19. Recarrega silenciosamente quando a aba volta a ficar visível (`visibilitychange`).
- **Exibição:** cartões de contagem; barra de ordens por status com segmento "Demais" = `totalOrdens − pendentes − emProducao − finalizadas` (inclui canceladas); produzidas × em aberto com percentual; parque de máquinas por status; ranking; atalhos para cadastros.
- **Frontend:** `pages/Dashboard.tsx`, `services/dashboard.ts`, `components/StatCard.tsx`.
- **Backend:** `DashboardController`, `DashboardService`, repositórios de máquina, produto e ordem.
- **Regras:** RN020; CI13.
- **Erros:** apenas os comuns (401 sem token; 500 só em exceção inesperada).
- **Dependências:** dados de F04–F06 (falhas não entram nas métricas, exceto indiretamente via status `MANUTENCAO`).
