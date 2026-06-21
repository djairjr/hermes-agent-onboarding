# Session Checkpoints — Schema Gap Analysis (08/06/2026)

## Descoberta

`insert_checkpoint()` em `identity_db.py` escreve apenas 15 das 33 colunas
do schema real de `session_checkpoints`. As colunas `model` e `provider`
não existem nem no insert nem no update allowed set — **nunca são populadas**.

## Gap Completo

| Coluna | Schema | insert | update | Populado | Nota |
|--------|--------|--------|--------|----------|------|
| id | uuid NN gen_random_uuid() | ✓ | - | ✓ | Auto |
| session_id | text NN | ✓ | ✓ | 80/80 (100%) | |
| session_title | text | ✓ | ✓ | ~50% | |
| **model** | text | **✗** | **✗** | 12/80 (15%) | **NUNCA escrito** |
| **provider** | text | **✗** | **✗** | 12/80 (15%) | **NUNCA escrito** |
| created_at | timestamptz | ✗ | ✗ | ✓ | Auto DEFAULT |
| updated_at | timestamptz | ✗ | ✗ | ✓ | Auto DEFAULT |
| territory | text NN | ✓ | ✓ | ✓ | |
| domain_scope | ARRAY | ✓ | ✓ | 50/80 (62%) | |
| operating_mode | text NN | ✓ | ✓ | ✓ | |
| vector_intent | text | ✓ | ✓ | ✓ | |
| target_capabilities | ARRAY | ✗ | ✓ | 12/80 (15%) | |
| discovery | text | ✓ | ✓ | ✓ | |
| pattern_recognized | text | ✗ | ✓ | ~40% | |
| consolidated_insights | text | ✓ | ✓ | ✓ | |
| legacy_refs | ARRAY | ✗ | ✓ | 18/80 (22%) | |
| occurred_at | date NN | ✓ | ✓ | ✓ | |
| status | text NN | ✓ | ✓ | ✓ | |
| project | text | ✗ | ✓ | 48/80 (60%) | |
| client | text | ✗ | ✓ | 16/80 (20%) | |
| next_step | text | ✓ | ✓ | ✓ | |
| blocker | text | ✗ | ✓ | ~10% | |
| tags | ARRAY | ✓ | ✓ | ~40% | |
| capability_refs | ARRAY | ✗ | ✓ | **0/80 (0%)** | |
| fault_refs | ARRAY | ✗ | ✓ | **0/80 (0%)** | |
| milestone_refs | ARRAY | ✗ | ✓ | **0/80 (0%)** | |
| decisions | jsonb | ✓ | ✓ | 14/80 (17%) | |
| value_amount | numeric | ✗ | ✓ | 4/80 (5%) | |
| value_currency | text | ✗ | ✓ | ~2% | |
| deleted_at | timestamptz | ✗ | ✓ | 0 | Soft delete |
| working_dir | text | ✗ | ✓ | 10/80 (12%) | |
| repo_path | text | ✗ | ✓ | ~2% | |
| embedding | vector(768) | ✓ (auto) | ✗ (auto) | ✓ | Auto na insert/create |

## Por que isso aconteceu

1. `insert_checkpoint()` foi criada em 02/06/2026 com 15 colunas — um subconjunto
   funcional para o problema imediato
2. O schema foi expandido depois (model/provider adicionados após 02/06)
3. `update_checkpoint()` foi criada em 03/06/2026 com `allowed` set que ignorou
   model/provider
4. Ninguém conferiu se INSERT e UPDATE cobrem todas as colunas do schema
5. capability_refs, fault_refs, milestone_refs foram definidos no design do
   checkpoint-workflow skill (PART 3) mas as funções INSERT/UPDATE nunca foram
   chamadas com esses campos — estão vazios na base inteira

## Impacto

- Não é possível saber qual modelo gerou qual checkpoint sem session store externo
- Cross-reference com identidade agêntica nunca aconteceu
- Benchmarks que precisam de model/provider por checkpoint têm 85% de dados faltantes
- 7 operating_modes existentes mas sem correlação com modelo/provedor

## Plano de Correção

`~/.hermes/plans/2026-06-08_073000-infra-checkpoints-model-provider.md`