# Validações e tratamento de erros

[← Índice](README.md)

## 1. Estrutura de erro do backend

Classe `dto/ErrorResponse` (`@JsonInclude(NON_NULL)`) — usada tanto pelo `GlobalExceptionHandler` quanto pelo `AuthenticationEntryPoint` de `SecurityConfig`:

| Campo | Tipo | Presente em |
|---|---|---|
| `status` | int | todos os erros tratados |
| `error` | string | `"Bad Request"`, `"Validation Failed"`, `"Unauthorized"`, `"Not Found"`, `"Method Not Allowed"`, `"Conflict"`, `"Unsupported Media Type"`, `"Internal Server Error"` |
| `message` | string | mensagem da exceção ou mensagem fixa (tabelas abaixo) |
| `timestamp` | LocalDateTime | todos — ▶ serializado como ISO-8601 local sem fuso, com fração variável de segundos (ex.: `"2026-11-01T20:20:46.6865666"` em Windows; `"2026-11-01T23:54:12.510145592"` no Docker, em UTC) |
| `path` | string | URI da requisição (sem query string) |
| `fields` | lista `{ field, message }` | somente erros de Bean Validation |

Exemplo real de erro de validação (▶ capturado em execução):
```json
{
  "status": 400,
  "error": "Validation Failed",
  "message": "Um ou mais campos são inválidos",
  "timestamp": "2026-11-01T20:20:51.1061137",
  "path": "/api/falhas",
  "fields": [
    { "field": "descricao", "message": "Descrição da falha deve ter no máximo 500 caracteres" }
  ]
}
```
▶ A ordem dos itens em `fields` **não segue** a ordem dos campos no DTO (ex.: cadastro vazio devolveu `password, email, name, cnpj, responsibleName, phone`). Testes não devem depender dessa ordem.

## 2. `GlobalExceptionHandler` (`exception/GlobalExceptionHandler.java`)

| Exceção | Origem | HTTP | `error` | `message` | Confiança |
|---|---|---|---|---|---|
| `IllegalArgumentException` | services (regras de negócio) | 400 | Bad Request | mensagem da exceção | ▶ |
| `InvalidCredentialsException` | `CompanyService.login` | 401 | Unauthorized | "Email ou senha inválidos" | ▶ |
| `NotFoundException` | services (recurso inexistente/de outra empresa) | 404 | Not Found | mensagem da exceção | ▶ |
| `MethodArgumentNotValidException` | `@Valid` nos controllers | 400 | Validation Failed | "Um ou mais campos são inválidos" + `fields` | ▶ |
| `MissingServletRequestParameterException` | `@RequestParam` obrigatório ausente (E08) | 400 | Bad Request | "Parâmetro obrigatório ausente: status" | ▶ |
| `MethodArgumentTypeMismatchException` | `?status=XYZ`, `{id}` não numérico | 400 | Bad Request | "Valor inválido para o parâmetro: <nome>" (`status` ou `id`) | ▶ |
| `HttpMessageNotReadableException` | JSON malformado, corpo ausente, enum inválido no corpo, número fora de `Integer`, tipo errado | 400 | Bad Request | "Corpo da requisição ausente, mal formatado ou com valores inválidos" | ▶ |
| `DataIntegrityViolationException` | restrição do banco violada (unicidade concorrente) | 409 | Conflict | "Operação viola uma restrição de integridade dos dados" | ▶ (corrida simulada) |
| `NoResourceFoundException` | rota inexistente (autenticado) | 404 | Not Found | "Recurso não encontrado" | ▶ |
| `HttpRequestMethodNotSupportedException` | método HTTP não mapeado | 405 | Method Not Allowed | "Método HTTP não suportado para este recurso: <MÉTODO>" | ▶ |
| `HttpMediaTypeNotSupportedException` | `Content-Type` diferente de JSON em POST | 415 | Unsupported Media Type | "Content-Type não suportado; use application/json" | ▶ |
| `Exception` (qualquer outra) | qualquer camada | 500 | Internal Server Error | "Erro interno do servidor" | ✅ (nenhuma entrada conhecida aciona este caso) |

Observações:
- Parâmetros de enum na query são **sensíveis a maiúsculas**: `?status=ativa` → 400 "Valor inválido para o parâmetro: status". ▶
- `HttpMessageNotReadableException` usa uma mensagem única; o teste não consegue distinguir pelo corpo se o problema foi JSON malformado, enum inválido ou número grande. ▶

### Erros de autenticação (fora do `GlobalExceptionHandler`)
Falhas de autenticação acontecem na cadeia de filtros do Spring Security, antes dos controllers. `SecurityConfig.unauthorizedEntryPoint()` responde **401** em JSON com o mesmo formato `ErrorResponse` (▶):
```json
{
  "status": 401,
  "error": "Unauthorized",
  "message": "Autenticação necessária: token ausente, inválido ou expirado",
  "timestamp": "2026-11-01T20:20:48.3268764",
  "path": "/api/produtos"
}
```
Acionado por: ausência do header `Authorization`; esquema diferente de `Bearer` (ex.: `Basic`); token malformado ou com assinatura inválida; token expirado (🔎, mesmo caminho em `JwtUtil.isValid`); token de empresa que não existe mais (🔎, `JwtAuthFilter` não autentica).

A autenticação é avaliada **antes** do roteamento: rota inexistente sem token → 401 (não 404). ✅

### Erros de CORS
Requisição com `Origin` fora da lista permitida (`app.cors.allowed-origins`, padrão `http://localhost:5173,http://localhost:5174`) → **403** sem `ErrorResponse` (▶ pré-voo `OPTIONS` com `Origin: http://localhost:3000`). Clientes de teste sem header `Origin` (curl, REST Assured, Postman) não são afetados.

## 3. Validações de entrada (backend)
Detalhadas em [regras-de-negocio.md](regras-de-negocio.md#parte-b--regras-de-validação-de-entrada-bean-validation) (RV01–RV06).

Observações:
- `@NotBlank` rejeita `null`, `""` e só espaços. O backend **não faz trim**: `"  Torno  "` é salvo com os espaços (o frontend faz `trim` antes de enviar em máquinas, produtos, falhas e cadastro). ✅
- `@Email` do Hibernate Validator aceita `x@y` (sem domínio de topo). ▶ O frontend usa `type="email"` do HTML nas telas.
- Tamanhos máximos: `descricao` da falha 500; `name`, `email`, `phone`, `responsibleName`, `nome` (produto e máquina) e `tipo` 255; `password` 72 (mínimo 6). Coincidem com o tamanho das colunas no banco (exceto a senha, que é armazenada como hash). ▶
- Não há limite superior para números além do tipo `Integer` (valores maiores → 400 por desserialização). ▶

## 4. Validações de negócio (backend)

| Validação | Mensagem | HTTP | Regra |
|---|---|---|---|
| E-mail duplicado | Email já cadastrado | 400 ▶ | RN001 |
| CNPJ duplicado | CNPJ já cadastrado | 400 ▶ | RN002 |
| Credenciais inválidas | Email ou senha inválidos | **401** ▶ | RN004 |
| Status nulo (service) | Status não pode ser nulo | 400 (inalcançável via HTTP; ver RN009) | RN009 |
| Máquina com vínculos | Não é possível excluir máquina com falhas ou ordens vinculadas | 400 ▶ | RN010 |
| Produto com ordens | Não é possível excluir produto com ordens vinculadas | 400 | RN011 |
| Máquina inativa na criação de ordem | Máquina está inativa e não pode receber ordens | 400 ▶ | RN013 |
| Iniciar ordem não pendente | Apenas ordens PENDENTES podem ser iniciadas | 400 | RN014 |
| Iniciar com máquina em manutenção | Máquina em manutenção, não é possível iniciar a ordem | 400 | RN015 |
| Finalizar ordem não em produção | Apenas ordens EM_PRODUCAO podem ser finalizadas | 400 | RN016 |
| Cancelar ordem não pendente | Apenas ordens PENDENTES podem ser canceladas | 400 ▶ | RN017 |
| Resolver falha já resolvida | Falha já está resolvida | 400 ▶ | RN021 |

## 5. Recursos inexistentes (404)

| Mensagem | Onde |
|---|---|
| Empresa não encontrada | `MaquinaService.criar`, `ProdutoService.criar`, `OrdemDeProducaoService.criar`, `FalhaMaquinaService.registrar` |
| Máquina não encontrada | `MaquinaService.alterarStatus` (▶), `MaquinaService.deletar`, `FalhaMaquinaService.registrar` |
| Máquina não encontrada nesta empresa | `OrdemDeProducaoService.criar` |
| Produto não encontrado | `ProdutoService.deletar` |
| Produto não encontrado nesta empresa | `OrdemDeProducaoService.criar` (▶ produto verificado antes da máquina) |
| Ordem não encontrada | `iniciar`, `finalizar`, `cancelar` |
| Falha não encontrada | `FalhaMaquinaService.resolver` |
| Recurso não encontrado | rota inexistente (`NoResourceFoundException`) |

## 6. Tratamento no frontend

### `lib/api.ts`
- 401 em rota não pública → limpa a sessão e redireciona para `/login` (se não estiver em `/login` ou `/register`). Com o backend agora respondendo 401 para token ausente/inválido/expirado, o logout automático é acionado. ▶ (verificado no navegador com token inválido)
- 401 do próprio login (rota pública) não dispara o logout; é tratado pela tela.
- Outros erros são repassados à tela.

### `lib/auth.ts`
- O token vem **somente** do `localStorage` (`authToken`). Não existe mais *fallback* para `VITE_AUTH_TOKEN`. ✅

### `lib/registerErrors.ts` — `getRegisterErrorMessage(err)` (usado em quase todas as telas)
Ordem de prioridade:
1. Corpo string → traduz termos genéricos (`mensagemApiParaPortugues`).
2. `fields[]` → junta as mensagens com espaço.
3. `errors[]` (formato padrão do Spring, não usado por este backend) → junta `defaultMessage`.
4. `message` → traduzida se for termo genérico (ex.: "Bad Request").
5. `error` → idem.
6. Mensagem por código HTTP (`mensagemPorStatusCadastro`: 400, 401, 403, 404, 408, 409, 413, 422, 429, 5xx).
7. Erros de rede/tempo esgotado.
8. Mensagem genérica.

Como todas as respostas de erro do backend trazem `message` em português, a tela exibe a mensagem do backend (ex.: um 409 mostra "Operação viola uma restrição de integridade dos dados").

### `getLoginErrorMessage` — 401 → "E-mail ou senha incorretos."; demais → `getRegisterErrorMessage`. Compatível com o backend atual (401). ✅

### `getOrdemErrorMessage` (telas de ordens) — reescreve a mensagem por palavras-chave, nesta ordem:

| Contém | Mensagem exibida | Mensagem do backend que casa |
|---|---|---|
| "inativa" | Não é possível criar ordem: a máquina está inativa. | RN013 |
| "manutenção" + termos de início | Não é possível iniciar a ordem: a máquina está em manutenção. | RN015 |
| "cancelar"/"cancelad"/"cancel" + ("pendente"/"apenas"/"only") | Só é possível cancelar ordens pendentes. | RN017 |
| "pendente" + ("inicia"/"start") | Só é possível iniciar ordens com status pendente. | RN014 |
| "em_producao"/"em produção" + ("finalizar"/"finish"/"apenas") | Só é possível finalizar ordens em produção. | RN016 |

✅ Pela lógica da função, cada uma das cinco mensagens do backend cai na linha correspondente. A regra de cancelamento é avaliada antes da regra de início. ▶ Verificado no navegador para o cancelamento: ordem cancelada por fora e depois "Cancelar" na tela → "Só é possível cancelar ordens pendentes.". Não há teste automatizado de `registerErrors.ts`.

### Validações exclusivas do frontend
| Tela | Validação |
|---|---|
| Register | aceite dos termos; CNPJ com dígitos verificadores; máscaras de CNPJ e telefone; `required` em todos os campos, **inclusive telefone** (▶ telefone vazio → "Preencha este campo.", nenhuma requisição) |
| Machines | capacidade numérica > 0 |
| ProductNew | tempo inteiro ≥ 1; nome não vazio |
| OrderNew | produto/máquina selecionados; quantidade inteira ≥ 1; máquina não `INATIVA` (e oculta da lista) |
| Falhas | máquina selecionada; descrição não vazia |
| Orders | "Iniciar" desabilitado se máquina em `MANUTENCAO`; "Cancelar" exibido **apenas** para `PENDENTE`; quando iniciar, finalizar ou cancelar é recusado, a mensagem fica na tela, o diálogo fecha e a lista de ordens é recarregada para mostrar o status real (▶ todos verificados no navegador) |

`lib/validation.ts`: `DEFAULT_MIN_PASSWORD_LENGTH = 6` (alinhado ao backend); `isValidPassword` não é usada pelas telas, que usam `minLength={6}`.

## 7. Comportamento para dados inválidos ou inexistentes (resumo ▶)

| Entrada | Resultado |
|---|---|
| Campo obrigatório ausente/vazio | 400 Validation Failed |
| Número ≤ 0 em campos com `@Min(1)` | 400 Validation Failed |
| Texto acima do tamanho máximo | 400 Validation Failed |
| CNPJ sem máscara | 400 Validation Failed |
| CNPJ com máscara mas dígitos verificadores inválidos | aceito pelo backend (só o front rejeita) |
| ID inexistente ou de outra empresa | 404 (exceto E17 → 200 `[]`) |
| Transição de estado inválida / falha já resolvida | 400 |
| Enum inválido, JSON malformado, corpo ausente, tipo errado, número > `Integer` | 400 Bad Request |
| `?status` ausente ou inválido; `{id}` não numérico | 400 Bad Request |
| Rota inexistente / método não suportado / `Content-Type` errado | 404 / 405 / 415 |
| Sem token / token inválido / esquema não `Bearer` | 401 |
| Credenciais de login inválidas | 401 |
| Cadastro concorrente com mesmo e-mail/CNPJ | 400 (verificação do service) ou 409 (restrição do banco) |
