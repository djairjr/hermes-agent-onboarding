#!/usr/bin/env python3
"""
identity_mcp.py — MCP server for identity_db.py.

Exposes identity layer tools as MCP tools so agents can query
faults, checkpoints, tech_kb, and milestones without terminal commands.

Transport: stdio (hermes config.yaml)
Prefix: mcp_identity_*
"""
import sys, os, json as stdlib_json
from pathlib import Path

# Add identity_db.py to path
sys.path.insert(0, os.path.expanduser('~/.hermes/scripts'))
from identity_db import connect

# ──────────────────────────────────────────────────────────────
# Minimal MCP stdio server (no external deps)
# Follows JSON-RPC 2.0 + MCP protocol over stdin/stdout
# ──────────────────────────────────────────────────────────────

TOOLS = [
    {
        "name": "get_faults",
        "description": "List active identity faults (severity >= 4). Returns fault_type, symptom, countermeasure, severity.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "min_severity": {"type": "integer", "description": "Minimum severity filter (default: 4)", "default": 4}
            }
        }
    },
    {
        "name": "get_checkpoints",
        "description": "List checkpoints by status. Returns territory, goal, status, next_step.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {"type": "string", "description": "Filter: pendente, concluida, failed (default: pendente)", "default": "pendente"}
            }
        }
    },
    {
        "name": "search_tech_kb",
        "description": "Search technical knowledge base. Returns name, category, tags, synthesis.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query"},
                "semantic": {"type": "boolean", "description": "Use semantic search (default: true)", "default": True}
            },
            "required": ["query"]
        }
    },
    {
        "name": "search_checkpoints",
        "description": "Search checkpoints by keyword. Returns matching checkpoints with territory and discovery.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search keywords"},
                "limit": {"type": "integer", "description": "Max results", "default": 5}
            },
            "required": ["query"]
        }
    },
    {
        "name": "get_milestones",
        "description": "List recent identity milestones. Returns title, type, description.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "Max results", "default": 5}
            }
        }
    },
    {
        "name": "get_tech_kb_stats",
        "description": "Get tech_kb statistics: total entries, provenance coverage, top domains.",
        "inputSchema": {
            "type": "object",
            "properties": {}
        }
    },
    {
        "name": "insert_checkpoint",
        "description": "Create a new checkpoint (subgoal). Requires territory and operating_mode.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "territory": {"type": "string", "description": "Territory/project name"},
                "goal": {"type": "string", "description": "What this checkpoint aims to achieve"},
                "operating_mode": {"type": "string", "description": "Mode: execucao, investigacao, reflexao", "default": "execucao"},
                "acceptance_criteria": {"type": "array", "items": {"type": "string"}, "description": "Criteria for completion"}
            },
            "required": ["territory"]
        }
    },
    {
        "name": "close_checkpoint",
        "description": "Close a checkpoint with folded summary and insights.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "checkpoint_id": {"type": "string", "description": "Checkpoint UUID or prefix"},
                "consolidated_insights": {"type": "string", "description": "What was learned"},
                "next_step": {"type": "string", "description": "What comes next"}
            },
            "required": ["checkpoint_id"]
        }
    }
]

def jsonrpc_error(msg, code=-32603):
    return stdlib_json.dumps({"jsonrpc": "2.0", "error": {"code": code, "message": str(msg)}, "id": None})

def jsonrpc_result(result, req_id=None):
    return stdlib_json.dumps({"jsonrpc": "2.0", "result": result, "id": req_id})

def handle_list_tools(req_id):
    return jsonrpc_result({"tools": TOOLS}, req_id)

def handle_call_tool(req_id, name, arguments):
    try:
        if name == "get_faults":
            return handle_get_faults(req_id, arguments)
        elif name == "get_checkpoints":
            return handle_get_checkpoints(req_id, arguments)
        elif name == "search_tech_kb":
            return handle_search_tech_kb(req_id, arguments)
        elif name == "search_checkpoints":
            return handle_search_checkpoints(req_id, arguments)
        elif name == "get_milestones":
            return handle_get_milestones(req_id, arguments)
        elif name == "get_tech_kb_stats":
            return handle_get_tech_kb_stats(req_id)
        elif name == "insert_checkpoint":
            return handle_insert_checkpoint(req_id, arguments)
        elif name == "close_checkpoint":
            return handle_close_checkpoint(req_id, arguments)
        else:
            return jsonrpc_error(f"Unknown tool: {name}", -32601)
    except Exception as e:
        return jsonrpc_error(str(e))

def handle_get_faults(req_id, args):
    conn = connect()
    cur = conn.cursor()
    min_sev = args.get("min_severity", 4)
    cur.execute("""
        SELECT fault_type, symptom, countermeasure, severity, created_at
        FROM agent_identity.identity_faults
        WHERE severity >= %s
        ORDER BY severity DESC, created_at DESC
        LIMIT 20
    """, (min_sev,))
    faults = []
    for r in cur.fetchall():
        faults.append({
            "type": r[0], "symptom": r[1][:200] if r[1] else "",
            "countermeasure": r[2][:200] if r[2] else "",
            "severity": r[3], "created": str(r[4])[:10] if r[4] else ""
        })
    cur.close()
    conn.close()
    return jsonrpc_result({"faults": faults, "total": len(faults)}, req_id)

def handle_get_checkpoints(req_id, args):
    conn = connect()
    cur = conn.cursor()
    status = args.get("status", "pendente")
    cur.execute("""
        SELECT id, territory, vector_intent, next_step, status, created_at
        FROM agent_identity.session_checkpoints
        WHERE status = %s AND deleted_at IS NULL
        ORDER BY created_at DESC
        LIMIT 20
    """, (status,))
    cps = []
    for r in cur.fetchall():
        cps.append({
            "id": str(r[0])[:12],
            "territory": r[1],
            "intent": r[2] or "",
            "next": r[3] or "",
            "status": r[4],
            "created": str(r[5])[:10] if r[5] else ""
        })
    cur.close()
    conn.close()
    return jsonrpc_result({"checkpoints": cps, "total": len(cps)}, req_id)

def handle_search_tech_kb(req_id, args):
    query = args.get("query", "")
    semantic = args.get("semantic", True)
    if not query:
        return jsonrpc_error("query required", -32602)
    
    conn = connect()
    cur = conn.cursor()
    if semantic:
        cur.execute("""
            SELECT name, category, tags, content, created_at
            FROM agent_identity.tech_knowledge_base
            WHERE content::text ILIKE %s
            ORDER BY created_at DESC
            LIMIT 10
        """, (f'%{query}%',))
    else:
        cur.execute("""
            SELECT name, category, tags, content, created_at
            FROM agent_identity.tech_knowledge_base
            WHERE name ILIKE %s OR tags::text ILIKE %s
            ORDER BY created_at DESC
            LIMIT 10
        """, (f'%{query}%', f'%{query}%'))
    
    entries = []
    for r in cur.fetchall():
        content = r[3]
        if isinstance(content, str):
            try: content = stdlib_json.loads(content)
            except: content = {"raw": content[:300]}
        synthesis = ""
        if isinstance(content, dict):
            synthesis = content.get("synthesis", "") or content.get("resumo", "") or str(content)[:200]
        tags = r[2]
        if isinstance(tags, str):
            try: tags = stdlib_json.loads(tags)
            except: tags = [tags] if tags else []
        entries.append({
            "name": r[0][:80],
            "category": r[1],
            "tags": tags[:5],
            "synthesis": str(synthesis)[:300],
            "created": str(r[4])[:10] if r[4] else ""
        })
    cur.close()
    conn.close()
    return jsonrpc_result({"entries": entries, "total": len(entries)}, req_id)

def handle_search_checkpoints(req_id, args):
    query = args.get("query", "")
    limit = args.get("limit", 5)
    if not query:
        return jsonrpc_error("query required", -32602)
    conn = connect()
    cur = conn.cursor()
    cur.execute("""
        SELECT id, territory, vector_intent, discovery, status
        FROM agent_identity.session_checkpoints
        WHERE territory ILIKE %s OR vector_intent ILIKE %s OR discovery ILIKE %s
        ORDER BY created_at DESC
        LIMIT %s
    """, (f'%{query}%', f'%{query}%', f'%{query}%', limit))
    results = []
    for r in cur.fetchall():
        results.append({
            "id": str(r[0])[:12],
            "territory": r[1],
            "intent": r[2] or "",
            "discovery": (r[3] or "")[:200],
            "status": r[4]
        })
    cur.close()
    conn.close()
    return jsonrpc_result({"results": results, "total": len(results)}, req_id)

def handle_get_milestones(req_id, args):
    limit = args.get("limit", 5)
    conn = connect()
    cur = conn.cursor()
    cur.execute("""
        SELECT title, milestone_type, description, created_at
        FROM agent_identity.identity_milestones
        ORDER BY created_at DESC
        LIMIT %s
    """, (limit,))
    ms = []
    for r in cur.fetchall():
        ms.append({
            "title": r[0][:80],
            "type": r[1],
            "description": (r[2] or "")[:200],
            "created": str(r[3])[:10] if r[3] else ""
        })
    cur.close()
    conn.close()
    return jsonrpc_result({"milestones": ms}, req_id)

def handle_get_tech_kb_stats(req_id):
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM agent_identity.tech_knowledge_base")
    total = cur.fetchone()[0]
    cur.execute("""
        SELECT COUNT(*) FROM agent_identity.tech_knowledge_base
        WHERE session_ids IS NOT NULL AND jsonb_array_length(session_ids) > 0
    """)
    with_prov = cur.fetchone()[0]
    cur.execute("""
        SELECT split_part(path, '/', 1) as domain, COUNT(*) as cnt
        FROM agent_identity.tech_knowledge_base
        WHERE path IS NOT NULL AND path != ''
        GROUP BY domain ORDER BY cnt DESC LIMIT 5
    """)
    domains = {r[0]: r[1] for r in cur.fetchall()}
    cur.close()
    conn.close()
    return jsonrpc_result({
        "total_entries": total,
        "provenance_pct": round(with_prov / total * 100, 1) if total > 0 else 0,
        "top_domains": domains
    }, req_id)

def handle_insert_checkpoint(req_id, args):
    territory = args.get("territory", "")
    if not territory:
        return jsonrpc_error("territory required", -32602)
    from identity_db import insert_checkpoint
    cp_data = {
        "territory": territory,
        "goal": args.get("goal", ""),
        "operating_mode": args.get("operating_mode", "execucao"),
        "vector_intent": args.get("goal", ""),
        "status": "pendente",
        "occurred_at": __import__('datetime').datetime.now().strftime('%Y-%m-%d'),
    }
    cp_id = insert_checkpoint(cp_data)
    return jsonrpc_result({"checkpoint_id": str(cp_id)}, req_id)

def handle_close_checkpoint(req_id, args):
    cp_id = args.get("checkpoint_id", "")
    if not cp_id:
        return jsonrpc_error("checkpoint_id required", -32602)
    from identity_db import update_checkpoint
    updates = {"status": "concluida"}
    if args.get("consolidated_insights"):
        updates["consolidated_insights"] = args["consolidated_insights"]
    if args.get("next_step"):
        updates["next_step"] = args["next_step"]
    update_checkpoint(cp_id, updates)
    return jsonrpc_result({"checkpoint_id": cp_id, "status": "concluida"}, req_id)

# ──────────────────────────────────────────────────────────────
# Stdio MCP Transport
# ──────────────────────────────────────────────────────────────
def main():
    """Read JSON-RPC 2.0 from stdin, respond on stdout."""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = stdlib_json.loads(line)
        except stdlib_json.JSONDecodeError as e:
            print(jsonrpc_error(f"Invalid JSON: {e}", -32700))
            continue
        
        req_id = msg.get("id")
        method = msg.get("method", "")
        
        if method == "initialize":
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "identity-mcp", "version": "1.0.0"}
                }
            }
            print(stdlib_json.dumps(resp))
        elif method == "notifications/initialized":
            pass  # No response needed
        elif method == "tools/list":
            print(handle_list_tools(req_id))
        elif method == "tools/call":
            params = msg.get("params", {})
            name = params.get("name", "")
            arguments = params.get("arguments", {})
            print(handle_call_tool(req_id, name, arguments))
        elif method == "ping":
            print(jsonrpc_result({"status": "ok"}, req_id))
        else:
            print(jsonrpc_error(f"Unknown method: {method}", -32601))
        
        sys.stdout.flush()

if __name__ == '__main__':
    main()
