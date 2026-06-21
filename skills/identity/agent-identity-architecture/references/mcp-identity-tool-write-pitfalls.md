# MCP identity tool writes — silent failure of nested dict content

**Date:** 2026-06-21
**Discovered while:** creating tech_kb entry `a910e222-cd34-4b97-89db-89fae05534b8` about the identity-supervisor plugin

## Symptom

`mcp_identity_insert_tech_kb`, `mcp_identity_insert_fault`, `mcp_identity_update_tech_kb`, `mcp_identity_update_fault` — writes arrive at the MCP server with empty fields even though the agent passed a populated dict.

Server-side message after the API fix (see "API improvement" below):
```
insert_tech_kb: 'content' is required and must be non-empty.
Provide a dict with at least 'synthesis' (1-3 sentence summary).
```

Or:
```
update_tech_kb: 'updates' dict is empty. Provide at least one field to update.
Allowed fields: ['category', 'content', 'name', 'notes', 'parent_id', 'path',
                  'session_ids', 'source', 'status', 'tags']
```

## Cause

The tool_use consumer in the Hermes Agent interface (somewhere between the agent's tool_use emission and the MCP client dispatch at `tools/mcp_tool.py:3168 session.call_tool(...)`) silently drops `object` typed fields from the args dict.

Verified pipeline — all of these pass `args` through unchanged:
1. `agent/tool_executor.py:275-279` — `function_args = json.loads(tool_call.function.arguments)` + fallback `{}` if JSON invalid
2. `agent/agent_runtime_helpers.py:237-343` — `sanitize_tool_call_arguments` corrects empty/broken args to `"{}"`
3. `hermes_cli/plugins.py:1860-1907` — `get_pre_tool_call_block_message` (only checks blocks, does not modify args)
4. `agent/tool_guardrails.py` — loop detection only, does not modify args
5. `tools/mcp_tool.py:3118-3125` — `_handler(args: dict, **kwargs)` receives dict directly
6. `tools/mcp_tool.py:3168` — `await session.call_tool(tool_name, arguments=args)` sends args directly

The drop happens **before step 1**, in the layer between the agent's tool_use emission (TUI/CLI interface) and `tool_executor.py`. **Not yet pinned to a specific file.** Candidates: `agent/conversation_loop.py`, `cli.py`, `gateway/run.py`.

## Workaround (validated 2026-06-21)

Bypass the tool_use consumer entirely by calling `identity_db.py` CLI directly:

```bash
# Insert tech_kb with rich content (~5.4KB JSON content was inserted successfully)
python3 ~/.hermes/scripts/identity_db.py insert-tech-kb '<json>'

# Update tech_kb (key=value pairs joined by comma)
python3 ~/.hermes/scripts/identity_db.py update-tech-kb <uuid> 'field=value,field2=value2'

# Insert fault
python3 ~/.hermes/scripts/identity_db.py insert-fault '<json>'

# Update fault (same key=value syntax)
python3 ~/.hermes/scripts/identity_db.py update-fault <uuid> 'key1=value1,key2=value2'
```

The CLI path uses `sys.argv[2]` as JSON directly (or stdin via `_read_input()`) and calls `insert_tech_kb(entry_data)` from `identity_db.py`. No tool_use consumer in the path, so nested dicts survive intact.

This is the canonical workaround documented in tech_kb entry `84b0e521-785` (Djair, 17/06) for `update_fault`. The same pattern applies to all identity_* MCP writes.

## Reads are not affected

`mcp_identity_get_*` and `mcp_identity_search_*` work normally. Only writes (insert/update) are broken. The bug is in the write path of the tool_use transport, not in the response path.

## Diagnostic steps when an MCP write "succeeds" but seems wrong

1. Run `mcp_identity_get_tech_kb_entry <returned_uuid>` (or the equivalent for faults/checkpoints).
2. Inspect the returned JSON — if content/fields/tags are empty `{}` but the entry was created, the bug fired.
3. Switch to the CLI workaround for the operation.

## API improvement (committed 2026-06-21, 21/06 session)

Before this session, `identity_db.update_tech_kb` raised a generic
`ValueError("Nenhum campo válido para atualizar")` for both empty dict and invalid keys. After this session:

- `identity_db.insert_tech_kb` validates that name, category, and content are non-empty; accepts content as dict OR JSON string; raises descriptive `ValueError` with allowed categories listed.
- `identity_db.update_tech_kb` distinguishes empty dict from invalid keys, lists allowed fields in both error cases.
- `identity_mcp.py` handlers wrap both calls in try/except and return `{"error": str(ve)}` instead of propagating exceptions.

**Backup:** `~/.hermes/scripts/identity_db.py.bak.20260621_084756` and `identity_mcp.py.bak.20260621_084756`.

This API improvement makes the bug **visible** (instead of silent empty inserts), but does NOT fix the underlying tool_use consumer issue. The CLI workaround is still required for writes needing rich content.

## Known limitation: MCP server caches old code in memory

Python does not auto-reload modules. After editing `identity_mcp.py` or `identity_db.py`, the running MCP process keeps the old module until reload.

- Use `/reload-mcp` slash command to restart all MCP servers in the current Hermes session.
- Or restart Hermes entirely (new session).
- `py_compile` confirming syntax OK does NOT mean the running server has the new code.

## Related tech_kb entries

- `5541cf7a-6cd` (Djair, 20/06) — "MCP identity tools: campos NOT NULL não documentados" — Djair observed retry patterns; root cause class is the same.
- `84b0e521-785` (Djair, 17/06) — `update_fault` rejected via MCP; CLI workaround documented.
- `a910e222-cd34-4b97-89db-89fae05534b8` (21/06) — example of successful insert via CLI workaround (5.4KB JSON content survived intact).
- `5b2da36a` — identity-supervisor terreno Hermes 0.16 + contrato hooks (related context on plugin development).

## Open investigation

Where exactly in the TUI/CLI layer does the dict nested get dropped? Pipeline verified clean from `tool_executor.py` onward. The bug is upstream — likely in the JSON serialization of tool_use blocks in `agent/conversation_loop.py`, `cli.py`, or `gateway/run.py`. Not yet pinned to a file. Not yet fixed structurally.
