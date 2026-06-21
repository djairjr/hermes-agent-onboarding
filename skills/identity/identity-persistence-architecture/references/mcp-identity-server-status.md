# MCP Identity Server Status (15/06/2026)

## Verification

As of 15/06/2026, the MCP identity server is **confirmed functional**.

Evidence from agent.log:
```
2026-06-15 16:39:25 INFO: MCP server 'identity' (stdio): registered 23 tool(s):
  mcp_identity_get_faults, mcp_identity_get_checkpoints, mcp_identity_search_tech_kb,
  mcp_identity_get_tech_kb_entry, mcp_identity_search_checkpoints,
  mcp_identity_hybrid_search, mcp_identity_get_milestones, mcp_identity_get_capabilities,
  mcp_identity_get_deliveries, mcp_identity_get_refs, mcp_identity_get_stats,
  mcp_identity_insert_checkpoint, mcp_identity_merge_checkpoint,
  mcp_identity_close_checkpoint, mcp_identity_update_checkpoint,
  mcp_identity_delete_checkpoint, mcp_identity_insert_fault, mcp_identity_update_fault,
  mcp_identity_delete_fault, mcp_identity_insert_milestone, mcp_identity_insert_tech_kb,
  mcp_identity_update_tech_kb, mcp_identity_delete_tech_kb
```

7 successful registrations occurred between 16:39 and 16:42 on 15/06/2026.
A tool call (`mcp_identity_merge_checkpoint`) was executed successfully at 10:52.

## Important config issue (resolved 15/06/2026)

The config.yaml had `HERMES_SESSION_ID: recamera-deploy-20260614` hardcoded in the
`identity` MCP server block (line 434). This caused all checkpoints inserted via MCP
to receive a stale session_id instead of the real runtime session.

**Fix:** Remove the `HERMES_SESSION_ID` env var from the identity MCP server block.
The `identity_db.py` (line 418-421) already reads `os.environ.get("HERMES_SESSION_ID")`
automatically — the runtime Hermes injects the real session ID into the MCP process.

**MCP server config (after fix):**
```yaml
identity:
    args:
        - ~/.hermes/scripts/identity_mcp.py
    command: ~/.hermes/hermes-agent/venv/bin/python3
    enabled: true
    env:
        PGVECTOR_DB: openbrain
        PGVECTOR_HOST: localhost
        PGVECTOR_PASS: ***PG_PASSWORD***
        PGVECTOR_PORT: "5433"
        PGVECTOR_USER: postgres
```

## Standalone test

The server responds correctly to MCP protocol:

```bash
printf '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"test-client","version":"1.0"}}}\n{"jsonrpc":"2.0","id":2,"method":"tools/list"}\n' | timeout 5 ~/.hermes/hermes-agent/venv/bin/python3 ~/.hermes/scripts/identity_mcp.py
```

Returns 23 tools (or 27 after the 15/06/2026 update adds 4 supervisor tools).

## Access hierarchy

1. **MCP tools** (`mcp_identity_*`) — preferred, auto-discovered by Hermes
2. **CLI** (`identity_db.py`) — fallback via terminal with venv activated

Previous belief that MCP identity was "broken" or "never worked" was incorrect.
The 68 errors in mcp-stderr.log were from an old configuration path
(`~/~/.hermes/...`) that was already replaced by the current
correct config (`~/.hermes/scripts/identity_mcp.py`).