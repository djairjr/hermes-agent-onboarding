# identity_db.py — Changlog e Justificativas

## v3.0.0 → v3.1.0 (14/06/2026)

### 1. `insert_tech_kb` — Colunas de hierarquia + provenance
**Mudança:** Adicionados campos `parent_id`, `path`, `session_ids`.
**Justificativa:** HORMA (arXiv 2606.11680) demonstra que workspace hierárquico filesystem-like + provenância melhora retrieval. `parent_id` permite árvore de entries. `path` mapeia para filesystem mirror. `session_ids` vincula ao FTS5 do lcm.db.
**Schema:** `tech_knowledge_base` (agent_identity).

### 2. `update_tech_kb` — Novos campos permitidos
**Mudança:** Adicionados `parent_id`, `path`, `session_ids` aos allowed fields.
**Justificativa:** Consistência com insert_tech_kb — permite atualizar hierarquia e provenância após criação.

### 3. `close-checkpoint` — (pendente) folded_summary
**Mudança:** Adicionar `folded_summary` JSONB aos allowed fields do update_checkpoint.
**Justificativa:** HIPIF (arXiv 2606.10507) demonstra que "folding" de subgoals completados em registros compactos reduz interferência de contexto longo. `folded_summary` armazena execution_summary, num_actions, terminal_state, session_ref, loops_detected.

### Migration pendente
```sql
ALTER TABLE agent_identity.session_checkpoints
ADD COLUMN IF NOT EXISTS folded_summary JSONB DEFAULT NULL;
```

### Referências
- HORMA: Organize then Retrieve (arXiv 2606.11680)
- HIPIF: Hierarchical Planning and Information Folding (arXiv 2606.10507)
