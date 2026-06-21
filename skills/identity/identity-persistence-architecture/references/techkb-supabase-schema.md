# tech_knowledge_base — Supabase Schema & Migration Reference

**Date discovered:** 2026-06-04
**Source:** Supabase REST API OpenAPI introspection + direct row sample

## Table Identity

| Property | Value |
|----------|-------|
| REST API path | `/rest/v1/tech_knowledge_base` |
| MCP tool prefix | `mcp_tech_kb_*` (Edge Function slug: `tech-kb`) |
| Schema | `public` |
| Row count | 239 (as of 2026-06-04) |

## Columns

| Column | Type | Nullable | Notes |
|--------|------|----------|-------|
| `id` | UUID | NOT NULL | PRIMARY KEY, `gen_random_uuid()` default |
| `user_id` | UUID | YES | NULL for all 239 entries (shared knowledge) |
| `name` | TEXT | NOT NULL | Entry title |
| `category` | TEXT | NOT NULL | One of: reference, pitfall, algorithm, spec, discovery, firmware, hardware |
| `tags` | JSONB | YES | Array of strings: `["tag1", "tag2"]` |
| `content` | JSONB | YES | Free-form JSON body. Structure varies by category |
| `notes` | TEXT | YES | Human notes |
| `source` | TEXT | YES | Origin of data |
| `status` | TEXT | YES | All entries: `"active"` |
| `created_at` | TIMESTAMPTZ | YES | Read-only |
| `updated_at` | TIMESTAMPTZ | YES | Read-only |

## Category Distribution

| Category | Count | Typical content |
|----------|-------|-----------------|
| reference | 104 | Datasheets, PIN mappings, SDK documentation |
| pitfall | 52 | Errors, workarounds, config traps |
| algorithm | 37 | Puzzle logic, state machines, calibration methods |
| spec | 18 | Hardware specs, protocol definitions |
| discovery | 14 | Breakthroughs, reverse-engineering results |
| firmware | 11 | Flashing procedures, firmware versions, build configs |
| hardware | 1 | Hardware-specific reference |

## Content JSON Structure (varies by category)

### pitfall entries
```json
{
  "symptom": "string — what went wrong",
  "solution": "string — how to fix",
  "root_cause": "string — why it happened",
  "prevencao": "string — how to prevent recurrence"
}
```

### reference entries
```json
{
  "synthesis": "string — summary paragraph",
  "key_insights": ["array of bullet points"],
  // plus domain-specific keys like "pinout", "protocol", "api_endpoints"
}
```

### algorithm entries
```json
{
  "inputs": ["list"],
  "processing": ["list of steps"],
  "outputs": ["list"],
  "validations": ["list of edge cases"],
  "pseudocode": "string or omitted"
}
```

## Migration SQL Template

```sql
CREATE TABLE agent_identity.tech_knowledge_base (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID,
    name        TEXT NOT NULL,
    category    TEXT NOT NULL DEFAULT 'reference',
    tags        JSONB DEFAULT '[]'::jsonb,
    content     JSONB DEFAULT '{}'::jsonb,
    notes       TEXT,
    source      TEXT,
    status      TEXT DEFAULT 'active',
    created_at  TIMESTAMPTZ DEFAULT now(),
    updated_at  TIMESTAMPTZ DEFAULT now()
);

-- For future embedding support:
-- ALTER TABLE agent_identity.tech_knowledge_base ADD COLUMN embedding vector(768);
-- CREATE INDEX idx_techkb_embedding ON agent_identity.tech_knowledge_base
--   USING hnsw (embedding vector_cosine_ops);
```
