# Modelo de dados

[← Índice](README.md)

Fonte: entidades em `javal-backend/production-system/src/main/java/com/industrial/productionsystem/entity/`. O esquema é **gerado pelo Hibernate** (`ddl-auto=update` em execução, `create-drop` nos testes); não há migrations nem scripts SQL. Nomes de coluna sem `@Column(name=…)` seguem a estratégia de nomes padrão do Spring Boot (*camelCase* → *snake_case*). ▶ Os nomes, tipos e restrições abaixo foram conferidos no DDL gerado pelo Hibernate em H2 (log de `OrdemDeProducaoRepositoryTest`) e no PostgreSQL 16 do `docker-compose` (`\d falhas_maquina`: `timestamp(6) without time zone`, `character varying(500)`, CHECK dos enums e chaves estrangeiras idênticos).

## Diagrama de relacionamentos

```mermaid
erDiagram
    companies ||--o{ produtos : "company_id"
    companies ||--o{ maquinas : "company_id"
    companies ||--o{ ordens_producao : "company_id"
    companies ||--o{ falhas_maquina : "company_id"
    produtos  ||--o{ ordens_producao : "produto_id"
    maquinas  ||--o{ ordens_producao : "maquina_id"
    maquinas  ||--o{ falhas_maquina : "maquina_id"
```

Forma resumida:

```
Company 1 ──< N Produto
Company 1 ──< N Maquina
Company 1 ──< N OrdemDeProducao >── N:1 Produto
                                 >── N:1 Maquina
Company 1 ──< N FalhaMaquina     >── N:1 Maquina
```

Todos os relacionamentos são **unidirecionais** `@ManyToOne(fetch = LAZY)` do lado filho; não há coleções `@OneToMany`, cascatas nem `orphanRemoval`.

## Entidades

### Company → tabela `companies`

| Atributo | Tipo Java | Coluna | Restrições |
|---|---|---|---|
| `id` | Long | `id` (bigint) | PK, `IDENTITY` |
| `name` | String | `name` varchar(255) | NOT NULL |
| `cnpj` | String | `cnpj` varchar(255) | NOT NULL, **UNIQUE** |
| `email` | String | `email` varchar(255) | NOT NULL, **UNIQUE** (sensível a maiúsculas — CI15) |
| `phone` | String | `phone` varchar(255) | NOT NULL |
| `responsibleName` | String | `responsible_name` varchar(255) | NOT NULL |
| `password` | String | `password` varchar(255) | NOT NULL (hash BCrypt; a senha em texto é limitada a 72 caracteres no DTO) |
| `createdAt` | LocalDateTime | `created_at` timestamp(6) | anulável no DDL; preenchido em `@PrePersist` |

Lombok: `@Builder`, `@Getter/@Setter`, construtores. Não há endpoint para alterar ou excluir empresa.

### Produto → `produtos`

| Atributo | Tipo | Coluna | Restrições |
|---|---|---|---|
| `id` | Long | `id` | PK, `IDENTITY` |
| `nome` | String | `nome` varchar(255) | NOT NULL |
| `tempoProducaoUnitario` | Integer | `tempo_producao_unitario` integer | NOT NULL |
| `company` | Company | `company_id` | FK, NOT NULL |

### Maquina → `maquinas`

| Atributo | Tipo | Coluna | Restrições |
|---|---|---|---|
| `id` | Long | `id` | PK |
| `nome` | String | `nome` varchar(255) | NOT NULL |
| `tipo` | String | `tipo` varchar(255) | NOT NULL |
| `status` | `StatusMaquina` | `status` varchar(255) | NOT NULL, `EnumType.STRING`, CHECK em (`ATIVA`,`INATIVA`,`MANUTENCAO`) |
| `statusAnteriorManutencao` | `StatusMaquina` | `status_anterior_manutencao` varchar(255) | anulável, mesmo CHECK; uso interno (RN018/RN019), não exposto na API |
| `capacidadePorHora` | Integer | `capacidade_por_hora` integer | NOT NULL |
| `company` | Company | `company_id` | FK, NOT NULL |

Construtores definem `status = ATIVA`. O construtor sem `Company` é usado apenas em testes de entidade.

### OrdemDeProducao → `ordens_producao`

| Atributo | Tipo | Coluna | Restrições |
|---|---|---|---|
| `id` | Long | `id` | PK |
| `produto` | Produto | `produto_id` | FK, NOT NULL |
| `maquina` | Maquina | `maquina_id` | FK, NOT NULL |
| `quantidade` | Integer | `quantidade` integer | NOT NULL |
| `status` | `StatusOrdem` | `status` varchar(255) | NOT NULL, STRING, CHECK em (`PENDENTE`,`EM_PRODUCAO`,`FINALIZADA`,`CANCELADA`) |
| `dataInicio` | LocalDateTime | `data_inicio` timestamp(6) | anulável; preenchida ao iniciar |
| `dataFim` | LocalDateTime | `data_fim` timestamp(6) | anulável; preenchida ao finalizar **ou** cancelar |
| `company` | Company | `company_id` | FK, NOT NULL |

Não há `@PrePersist` nem data de criação.

### FalhaMaquina → `falhas_maquina`

| Atributo | Tipo | Coluna | Restrições |
|---|---|---|---|
| `id` | Long | `id` | PK |
| `descricao` | String | `descricao` varchar(500) | NOT NULL (o DTO limita a 500) |
| `severidade` | `SeveridadeFalha` | `severidade` varchar(255) | NOT NULL, STRING, CHECK em (`BAIXA`,`MEDIA`,`ALTA`,`CRITICA`) |
| `status` | `StatusFalha` | `status` varchar(255) | NOT NULL, STRING, CHECK em (`ABERTA`,`RESOLVIDA`) |
| `dataAbertura` | LocalDateTime | `data_abertura` timestamp(6) | NOT NULL; `@PrePersist` preenche se nulo |
| `dataResolucao` | LocalDateTime | `data_resolucao` timestamp(6) | anulável; gravada uma única vez (RN021) |
| `maquina` | Maquina | `maquina_id` | FK, NOT NULL |
| `company` | Company | `company_id` | FK, NOT NULL |

`@PrePersist` também define `status = ABERTA` se nulo.

Chaves estrangeiras (▶ DDL): `falhas_maquina.company_id → companies`, `falhas_maquina.maquina_id → maquinas`, `maquinas.company_id → companies`, `ordens_producao.company_id → companies`, `ordens_producao.maquina_id → maquinas`, `ordens_producao.produto_id → produtos`, `produtos.company_id → companies`. Nenhuma tem `ON DELETE CASCADE`.

## Enums

| Enum | Valores | Usado em |
|---|---|---|
| `StatusMaquina` | `ATIVA`, `INATIVA`, `MANUTENCAO` | `Maquina.status`, `Maquina.statusAnteriorManutencao`, query `status` de E08 |
| `StatusOrdem` | `PENDENTE`, `EM_PRODUCAO`, `FINALIZADA`, `CANCELADA` | `OrdemDeProducao.status` |
| `StatusFalha` | `ABERTA`, `RESOLVIDA` | `FalhaMaquina.status` |
| `SeveridadeFalha` | `BAIXA`, `MEDIA`, `ALTA`, `CRITICA` | `FalhaMaquina.severidade` (só informativa; nenhuma regra depende dela) |

## Regras de persistência

| Regra | Evidência |
|---|---|
| Toda entidade de negócio pertence a uma empresa (`company_id NOT NULL`) e é sempre consultada com o `companyId` do token. | entidades + repositórios |
| Unicidade de `email` e `cnpj` validada no service e garantida no banco; violação no banco → 409 (CI12). | `CompanyService.register`, `@Column(unique = true)`, `GlobalExceptionHandler.handleDataIntegrity` |
| Tamanho dos textos validado antes de chegar ao banco (`@Size` igual ao tamanho da coluna). | DTOs `*Request` |
| Falha resolvida é imutável pela API (não pode ser resolvida de novo). | `FalhaMaquinaService.resolver` (RN021) |
| Exclusões são físicas (`repository.delete`), não lógicas; só existem para máquina e produto, e são bloqueadas se houver vínculos. | `MaquinaService.deletar`, `ProdutoService.deletar` |
| Ordens e falhas nunca são excluídas pela API; ordens canceladas permanecem como histórico. | ausência de endpoint |
| Registro e resolução de falha atualizam falha + máquina na mesma transação. | `@Transactional` em `FalhaMaquinaService` |
| Datas são geradas no servidor (`LocalDateTime.now()`), sem fuso horário; colunas `timestamp(6)`. | services, DDL |
| Não há *optimistic locking* (`@Version`) nem auditoria além de `created_at` em `companies`. | entidades |

## Consultas customizadas (`OrdemDeProducaoRepository`)

| Método | JPQL / regra |
|---|---|
| `sumQuantidadeByCompanyIdAndStatus` | `SELECT COALESCE(SUM(o.quantidade), 0) … WHERE company.id = :companyId AND status = :status` |
| `sumQuantidadeByCompanyIdAndStatusIn` | idem com `status IN :statuses` |
| `findFinalizadasComMaquina` | `SELECT o … JOIN FETCH o.maquina WHERE company.id = :companyId AND status = 'FINALIZADA'` |

Demais métodos são consultas derivadas (`findByCompanyId`, `findByIdAndCompanyId`, `existsBy…`, `countBy…`).

## Dependências entre entidades (ordem de criação/remoção)

1. `Company` (via E01) →
2. `Produto` e `Maquina` (independentes entre si) →
3. `OrdemDeProducao` (exige Produto + Maquina) e `FalhaMaquina` (exige Maquina).

Remoção: só é possível remover `Produto` sem ordens e `Maquina` sem ordens e sem falhas.
