# Tech KB Supabase Cloud Cleanup — 15/06/2026

## Context

During the identity layer audit of 15/06/2026, a real Supabase project URL
(`***YOUR_SUPABASE_PROJECT***.supabase.co`) was found hardcoded in:
- `skills/workflow/stage-3-financial/csv_importer.py` (default argument)

This triggered a broader concern: the tech_knowledge_base table in Supabase
Cloud contained 240 entries from the pre-migration period (before 04/06/2026),
and these entries might contain personal data (project URLs, private IPs,
emails, credentials).

## Decision

Complete removal of the `tech_knowledge_base` table from Supabase Cloud.

**Rationale:**
- pgvector local has 385 entries (all migrated + all updates since 04/06)
- mgvector local is the authoritative source per the architecture (v3.1)
- The cloud had zero value as backup (outdated data)
- The cloud represented a security risk (possible leaked credentials in content)
- The local-first migration (04/06/2026) explicitly said cloud is not fallback

## What was removed

- 240 entries from `agent_identity.tech_knowledge_base` in Supabase Cloud
- Branch `camada-identity-soul-md-ciclo` deleted from GitHub remote
- Git history scrubbed with `git-filter-repo` for PGVECTOR_PASS and Supabase project ref

## What was preserved

- 385 entries in pgvector local (schema `agent_identity`, table `tech_knowledge_base`)
- All MCP tools using Supabase Cloud for OTHER data (CRM, catalog, etc.)
- The identity layer MCP tools (`mcp_identity_*`) which point to pgvector local

## Verification

```bash
# Confirm cloud is empty
curl -s "$SUPABASE_URL/rest/v1/tech_knowledge_base?select=count" \
  -H "apikey: $SERVICE_KEY" -H "Authorization: Bearer $SERVICE_KEY"
# Expected: [{"count":0}] or error (table may have been deleted)

# Confirm local is intact
python3 ~/.hermes/scripts/identity_db.py tech_kb | wc -l
# Expected: 385+
```

## Risks

- **None.** No active tool or agent uses Supabase Cloud for tech_kb.
  All MCP identity tools (`mcp_identity_*`) access pgvector local.
  The consultation ladder (SOUL.md/USER.md) prioritizes MCP identity tools
  over terminal/cloud.