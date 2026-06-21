#!/usr/bin/env python3
"""
identity_mcp.py v3.0.0 — MCP server for identity layer (identity_db.py).
Uses official MCP SDK. Transport: stdio.
Full 1:1 replacement for identity_db.py CLI.

Tools exposed with prefix mcp_identity_*:
  READ:     get_faults, get_checkpoints, get_checkpoint_full, get_fault_full,
            search_tech_kb, get_tech_kb_entry, search_checkpoints,
            get_milestones, get_capabilities, get_deliveries,
            get_refs, get_stats, hybrid_search
  WRITE:    insert_checkpoint, insert_fault, insert_milestone, insert_tech_kb,
            close_checkpoint, update_checkpoint, update_fault, update_tech_kb,
            delete_checkpoint, delete_fault, delete_tech_kb, merge_checkpoint,
            record_failed_attempt, record_abandoned_hypothesis,
            set_next_step_command, get_failed_attempts

SYNC NOTICE: Os allowed sets em identity_db.py (update_checkpoint linha 220,
update_fault linha 306, update_tech_kb linha 740) e as colunas NOT NULL do
DB definem quais campos os schemas abaixo enumeram. Se identity_db.py
adicionar um campo novo no allowed set, o schema MCP correspondente precisa
ser atualizado MANUALMENTE.
"""

import sys, os, json as stdlib_json
from datetime import datetime

sys.path.insert(0, os.path.expanduser('~/.hermes/scripts'))

try:
    from mcp.server import Server, NotificationOptions
    from mcp.server.models import InitializationOptions
    from mcp.types import (
        TextContent, Tool,
        ListToolsResult, CallToolResult,
        ErrorData
    )
    import mcp.server.stdio
except ImportError:
    print("MCP SDK not available. Install: pip install mcp", file=sys.stderr)
    sys.exit(1)

from identity_db import (
    connect, query_faults, query_capabilities, query_milestones,
    query_checkpoints, query_tech_kb, get_tech_kb,
    insert_fault, insert_checkpoint, insert_milestone, insert_tech_kb,
    update_checkpoint, update_fault, update_tech_kb,
    close_checkpoint, delete_checkpoint, delete_fault, delete_tech_kb,
    merge_checkpoint, hybrid_search, semantic_search,
    get_active_identity_refs, make_embedding,
    record_failed_attempt, record_abandoned_hypothesis,
    set_next_step_command, get_failed_attempts,
)

server = Server("identity-mcp")

# ---------------------------------------------------------------------------
# Schema constants — shared definitions to avoid duplication
# ---------------------------------------------------------------------------

# content object schema for insert_tech_kb and update_tech_kb.fields.content
_CONTENT_SCHEMA = {
    "type": "object",
    "description": (
        "Content payload. 'synthesis' is REQUIRED (1-3 sentence summary "
        "used for embedding search). 'details' is an OPTIONAL object with "
        "arbitrary key-value pairs. 'source_url' is OPTIONAL string. "
        "'examples' is OPTIONAL array of strings. "
        "Example: {\"synthesis\": \"Quick summary\", \"details\": {\"key1\": \"value1\"}}"
    ),
    "properties": {
        "synthesis": {
            "type": "string",
            "description": "REQUIRED: 1-3 sentence summary of the entry. Used for embedding search."
        },
        "details": {
            "type": "object",
            "description": "OPTIONAL: arbitrary key-value pairs with nested structure allowed.",
            "additionalProperties": True
        },
        "source_url": {
            "type": "string",
            "description": "OPTIONAL: URL to original source material."
        },
        "examples": {
            "type": "array",
            "items": {"type": "string"},
            "description": "OPTIONAL: list of example strings illustrating the entry's concept."
        }
    },
    "required": ["synthesis"],
    "additionalProperties": True
}

# update_checkpoint fields — source: identity_db.py allowed set (linha 220-228)
_UPDATE_CHECKPOINT_FIELDS = {
    "type": "object",
    "description": (
        "Fields to update. At least one field required. "
        "Allowed: status, territory, operating_mode, vector_intent, "
        "discovery, next_step, consolidated_insights, project, client, "
        "blocker, tags, decisions, model, provider, working_dir, "
        "failed_attempts, abandoned_reasoning, next_step_command."
    ),
    "properties": {
        "status": {"type": "string", "description": "Checkpoint status: pendente, concluida, failed."},
        "territory": {"type": "string", "description": "Territory/project name."},
        "operating_mode": {"type": "string", "description": "Mode: reflexiva, conceitual, execucao, diagnostico, pesquisa, planejamento, decisao, revisao, teste, validacao."},
        "vector_intent": {"type": "string", "description": "Intent vector text for semantic search."},
        "discovery": {"type": "string", "description": "What was discovered so far."},
        "next_step": {"type": "string", "description": "Next action."},
        "consolidated_insights": {"type": "string", "description": "Consolidated insights when closing checkpoint."},
        "project": {"type": "string", "description": "Project name."},
        "client": {"type": "string", "description": "Client name."},
        "blocker": {"type": "string", "description": "Current blocker if any."},
        "tags": {"type": "array", "items": {"type": "string"}, "description": "Tags for categorization."},
        "decisions": {"type": "array", "items": {"type": "object", "additionalProperties": True}, "description": "Decisions made during this checkpoint."},
        "model": {"type": "string", "description": "Model name."},
        "provider": {"type": "string", "description": "Provider name."},
        "working_dir": {"type": "string", "description": "Working directory."},
        "failed_attempts": {"type": "array", "items": {"type": "object", "additionalProperties": True}, "description": "Failed attempts log."},
        "abandoned_reasoning": {"type": "array", "items": {"type": "object", "additionalProperties": True}, "description": "Abandoned hypotheses log."},
        "next_step_command": {"type": "string", "description": "Exact command/tool call for next step."}
    },
    "additionalProperties": False
}

# update_fault fields — source: identity_db.py allowed set (linha 306-309)
_UPDATE_FAULT_FIELDS = {
    "type": "object",
    "description": (
        "Fields to update. At least one field required. "
        "Allowed: fault_type, symptom, root_cause, blocks, "
        "evidence_session, evidence_quote, countermeasure, severity, "
        "trigger_pattern, bias_category."
    ),
    "properties": {
        "fault_type": {"type": "string", "description": "Short identifier for the fault type."},
        "symptom": {"type": "string", "description": "Observable symptom."},
        "root_cause": {"type": "string", "description": "Root cause analysis."},
        "blocks": {"type": "array", "items": {"type": "string"}, "description": "What this fault blocks."},
        "evidence_session": {"type": "string", "description": "Session ID where evidence was found."},
        "evidence_quote": {"type": "string", "description": "Quote from evidence."},
        "countermeasure": {"type": "string", "description": "Countermeasure to prevent recurrence."},
        "severity": {"type": "integer", "description": "Severity 1-5."},
        "trigger_pattern": {"type": "array", "items": {"type": "object", "additionalProperties": True}, "description": "Pattern that triggers this fault."},
        "bias_category": {"type": "string", "description": "Cognitive bias category: confirmation, anchoring, availability, overconfidence, hindsight, status_quo, framing, groupthink, self_serving, optimism, loss_aversion, normalcy."}
    },
    "additionalProperties": False
}

# update_tech_kb fields — source: identity_db.py allowed set (linha 740-741)
# NOTE: parent_id and session_ids excluded — internal use, not exposed to LLM.
_UPDATE_TECH_KB_FIELDS = {
    "type": "object",
    "description": (
        "Fields to update. At least one field required. "
        "Allowed: name, category, content, tags, source, notes, status, path."
    ),
    "properties": {
        "name": {"type": "string", "description": "Entry name/title."},
        "category": {"type": "string", "description": "Category: reference, pattern, guide, analysis, config, architecture, lessons_learned."},
        "content": _CONTENT_SCHEMA,
        "tags": {"type": "array", "items": {"type": "string"}, "description": "Search-indexing tags."},
        "source": {"type": "string", "description": "Source of the information."},
        "notes": {"type": "string", "description": "Optional notes."},
        "status": {"type": "string", "description": "Status: active, inactive."},
        "path": {"type": "string", "description": "Hierarchical path (e.g. 'infra/hermes/mcp')."}
    },
    "additionalProperties": False
}


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        # ===================================================================
        # READ TOOLS
        # ===================================================================
        Tool(
            name="get_faults",
            description="List active identity faults (severity >= 4). Returns fault_type, symptom, countermeasure, severity. Use full=true for untruncated fields.",
            inputSchema={
                "type": "object",
                "properties": {
                    "min_severity": {"type": "integer", "description": "Minimum severity (default: 4)"},
                    "limit": {"type": "integer", "description": "Max results (default: 10)"},
                    "semantic": {"type": "string", "description": "Optional semantic search query"},
                    "full": {"type": "boolean", "description": "If true, return full symptom/countermeasure/root_cause without truncation (default: false)"}
                },
                "additionalProperties": False
            }
        ),
        Tool(
            name="get_checkpoints",
            description="List checkpoints by status: pendente, concluida, failed. Use full=true for untruncated discovery/intent/next_step.",
            inputSchema={
                "type": "object",
                "properties": {
                    "status": {"type": "string", "description": "Filter by status (default: pendente)"},
                    "limit": {"type": "integer", "description": "Max results (default: 5)"},
                    "semantic": {"type": "string", "description": "Optional semantic search query"},
                    "full": {"type": "boolean", "description": "If true, return full discovery/intent/next_step without truncation (default: false)"}
                },
                "additionalProperties": False
            }
        ),
        Tool(
            name="get_checkpoint_full",
            description="Get a single checkpoint with ALL fields untruncated: territory, vector_intent, status, discovery, next_step, failed_attempts, abandoned_reasoning, next_step_command, created_at, updated_at, tags, capability_refs, fault_refs, milestone_refs. Use this for curadoria/consolidation instead of get_checkpoints when you need the full discovery.",
            inputSchema={
                "type": "object",
                "properties": {
                    "checkpoint_id": {"type": "string", "description": "Checkpoint UUID or prefix (8+ chars)"}
                },
                "required": ["checkpoint_id"],
                "additionalProperties": False
            }
        ),
        Tool(
            name="get_fault_full",
            description="Get a single fault with ALL fields untruncated: fault_type, symptom, root_cause, countermeasure, severity, evidence_session, created_at, updated_at. Use this for curadoria/consolidation instead of get_faults when you need the full symptom/root_cause/countermeasure.",
            inputSchema={
                "type": "object",
                "properties": {
                    "fault_id": {"type": "string", "description": "Fault UUID or prefix (8+ chars)"}
                },
                "required": ["fault_id"],
                "additionalProperties": False
            }
        ),
        Tool(
            name="search_tech_kb",
            description="Search technical knowledge base. Returns name, category, tags, synthesis.",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query"},
                    "category": {"type": "string", "description": "Filter by category: reference, pattern, guide, analysis, config, architecture, lessons_learned, pitfall, protocol, spec, discovery"},
                    "semantic": {"type": "boolean", "description": "Use semantic similarity search (default: false)"},
                    "limit": {"type": "integer", "description": "Max results (default: 10)"}
                },
                "required": ["query"],
                "additionalProperties": False
            }
        ),
        Tool(
            name="get_tech_kb_entry",
            description="Get a single tech_kb entry by ID or UUID prefix. Returns full content, tags, source, notes, status.",
            inputSchema={
                "type": "object",
                "properties": {
                    "entry_id": {"type": "string", "description": "Entry UUID or prefix (8+ chars)"}
                },
                "required": ["entry_id"],
                "additionalProperties": False
            }
        ),
        Tool(
            name="search_checkpoints",
            description="Search checkpoints by keyword in territory, intent, or discovery.",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search keywords"},
                    "limit": {"type": "integer", "description": "Max results (default: 5)"}
                },
                "required": ["query"],
                "additionalProperties": False
            }
        ),
        Tool(
            name="hybrid_search",
            description="Hybrid FTS+vector search across identity tables (checkpoints, faults, capabilities, milestones, deliveries, tech_kb).",
            inputSchema={
                "type": "object",
                "properties": {
                    "table": {"type": "string", "description": "Table: checkpoints, faults, capabilities, milestones, deliveries, tech_kb"},
                    "query": {"type": "string", "description": "Search query"},
                    "limit": {"type": "integer", "description": "Max results (default: 5)"}
                },
                "required": ["table", "query"],
                "additionalProperties": False
            }
        ),
        Tool(
            name="get_milestones",
            description="List recent identity milestones.",
            inputSchema={
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "description": "Max results (default: 5)"}
                },
                "additionalProperties": False
            }
        ),
        Tool(
            name="get_capabilities",
            description="List active agent capabilities.",
            inputSchema={
                "type": "object",
                "properties": {
                    "status": {"type": "string", "description": "Filter by status (default: active)"},
                    "limit": {"type": "integer", "description": "Max results (default: 20)"}
                },
                "additionalProperties": False
            }
        ),
        Tool(
            name="get_deliveries",
            description="List identity deliveries (concrete outputs produced).",
            inputSchema={
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "description": "Max results (default: 10)"}
                },
                "additionalProperties": False
            }
        ),
        Tool(
            name="get_refs",
            description="Get active identity refs: fault_refs, capability_refs, milestone_refs UUIDs for linking checkpoints.",
            inputSchema={"type": "object", "properties": {}, "additionalProperties": False}
        ),
        Tool(
            name="get_stats",
            description="Get overall identity layer statistics: faults, checkpoints, milestones, tech_kb, capabilities, deliveries counts.",
            inputSchema={"type": "object", "properties": {}, "additionalProperties": False}
        ),

        # ===================================================================
        # WRITE TOOLS
        # ===================================================================
        Tool(
            name="insert_checkpoint",
            description="Create a new checkpoint (subgoal). Returns the checkpoint UUID. 'territory' is required. 'operating_mode' defaults to 'execucao' if omitted.",
            inputSchema={
                "type": "object",
                "properties": {
                    "territory": {"type": "string", "description": "REQUIRED: Territory/project name."},
                    "goal": {"type": "string", "description": "What this checkpoint aims to achieve. Stored as vector_intent for semantic search."},
                    "operating_mode": {"type": "string", "description": "Mode: reflexiva, conceitual, execucao, diagnostico, pesquisa, planejamento, decisao, revisao, teste, validacao. Default: execucao."},
                    "discovery": {"type": "string", "description": "What was discovered so far."},
                    "next_step": {"type": "string", "description": "Next action."},
                    "tags": {"type": "array", "items": {"type": "string"}, "description": "Tags for categorization."},
                    "project": {"type": "string", "description": "Project name."},
                    "client": {"type": "string", "description": "Client name."},
                    "blocker": {"type": "string", "description": "Current blocker if any."},
                    "model": {"type": "string", "description": "Model name (auto-filled from env if available)."},
                    "provider": {"type": "string", "description": "Provider name (auto-filled from env if available)."},
                    "working_dir": {"type": "string", "description": "Working directory."}
                },
                "required": ["territory"],
                "additionalProperties": False
            }
        ),
        Tool(
            name="merge_checkpoint",
            description="Insert or merge into an existing pending checkpoint of the same territory (extends discoveries). If no pending checkpoint exists for the territory, creates a new one.",
            inputSchema={
                "type": "object",
                "properties": {
                    "territory": {"type": "string", "description": "REQUIRED: Territory/project name. Must match existing pending checkpoint to merge."},
                    "discovery": {"type": "string", "description": "New discovery to merge into existing checkpoint's discovery field."},
                    "next_step": {"type": "string", "description": "Updated next step (replaces existing)."},
                    "operating_mode": {"type": "string", "description": "Mode (used only if creating new checkpoint): reflexiva, conceitual, execucao, diagnostico, pesquisa, planejamento, decisao, revisao, teste, validacao. Default: execucao."},
                    "tags": {"type": "array", "items": {"type": "string"}, "description": "Tags to merge into existing checkpoint tags."},
                    "consolidated_insights": {"type": "string", "description": "Insights to merge into existing checkpoint."},
                    "model": {"type": "string", "description": "Model name."},
                    "provider": {"type": "string", "description": "Provider name."}
                },
                "required": ["territory"],
                "additionalProperties": False
            }
        ),
        Tool(
            name="close_checkpoint",
            description="Close a checkpoint with insights and folded summary. Sets status to 'concluida'.",
            inputSchema={
                "type": "object",
                "properties": {
                    "checkpoint_id": {"type": "string", "description": "Checkpoint UUID or prefix"},
                    "consolidated_insights": {"type": "string", "description": "What was learned."},
                    "next_step": {"type": "string", "description": "What comes next."}
                },
                "required": ["checkpoint_id"],
                "additionalProperties": False
            }
        ),
        Tool(
            name="update_checkpoint",
            description="Update specific fields of an existing checkpoint. 'fields' must contain at least one allowed field.",
            inputSchema={
                "type": "object",
                "properties": {
                    "checkpoint_id": {"type": "string", "description": "Checkpoint UUID or prefix"},
                    "fields": _UPDATE_CHECKPOINT_FIELDS
                },
                "required": ["checkpoint_id", "fields"],
                "additionalProperties": False
            }
        ),
        Tool(
            name="delete_checkpoint",
            description="Hard delete a checkpoint by UUID or prefix.",
            inputSchema={
                "type": "object",
                "properties": {
                    "checkpoint_id": {"type": "string", "description": "Checkpoint UUID or prefix"}
                },
                "required": ["checkpoint_id"],
                "additionalProperties": False
            }
        ),
        Tool(
            name="insert_fault",
            description="Insert a new identity fault. Returns the fault UUID. Required: fault_type, symptom, countermeasure.",
            inputSchema={
                "type": "object",
                "properties": {
                    "fault_type": {"type": "string", "description": "Short identifier for the fault type."},
                    "symptom": {"type": "string", "description": "Observable symptom."},
                    "root_cause": {"type": "string", "description": "Root cause analysis."},
                    "countermeasure": {"type": "string", "description": "Countermeasure to prevent recurrence."},
                    "severity": {"type": "integer", "description": "Severity 1-5 (default: 5)"},
                    "evidence_session": {"type": "string", "description": "Session ID where evidence was found."},
                    "evidence_quote": {"type": "string", "description": "Quote from evidence."},
                    "blocks": {"type": "array", "items": {"type": "string"}, "description": "What this fault blocks."},
                    "bias_category": {"type": "string", "description": "Cognitive bias: confirmation, anchoring, availability, overconfidence, hindsight, status_quo, framing, groupthink, self_serving, optimism, loss_aversion, normalcy."}
                },
                "required": ["fault_type", "symptom", "countermeasure"],
                "additionalProperties": False
            }
        ),
        Tool(
            name="update_fault",
            description="Update specific fields of an existing fault. 'fields' must contain at least one allowed field.",
            inputSchema={
                "type": "object",
                "properties": {
                    "fault_id": {"type": "string", "description": "Fault UUID or prefix"},
                    "fields": _UPDATE_FAULT_FIELDS
                },
                "required": ["fault_id", "fields"],
                "additionalProperties": False
            }
        ),
        Tool(
            name="delete_fault",
            description="Hard delete a fault by UUID or prefix.",
            inputSchema={
                "type": "object",
                "properties": {
                    "fault_id": {"type": "string", "description": "Fault UUID or prefix"}
                },
                "required": ["fault_id"],
                "additionalProperties": False
            }
        ),
        Tool(
            name="insert_milestone",
            description="Insert a new identity milestone. Returns the milestone UUID. Required: title, milestone_type.",
            inputSchema={
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Milestone title."},
                    "milestone_type": {"type": "string", "description": "Type: infrastructure, behavior, capability, execution."},
                    "description": {"type": "string", "description": "Detailed description."},
                    "significance": {"type": "string", "description": "Significance of this milestone."}
                },
                "required": ["title", "milestone_type"],
                "additionalProperties": False
            }
        ),
        Tool(
            name="insert_tech_kb",
            description=(
                "Insert a new tech_kb entry. Returns the entry UUID. "
                "The 'content' field is REQUIRED and must be an object with at "
                "least 'synthesis' (1-3 sentence summary). "
                "Example content: {\"synthesis\": \"Quick summary\", "
                "\"details\": {\"key1\": \"value1\"}}"
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Entry name/title."},
                    "category": {"type": "string", "description": "Category: reference, pattern, guide, analysis, config, architecture, lessons_learned, pitfall, protocol, spec, discovery."},
                    "content": _CONTENT_SCHEMA,
                    "tags": {"type": "array", "items": {"type": "string"}, "description": "Search-indexing tags."},
                    "source": {"type": "string", "description": "Source of the information (URL, paper, conversation date)."},
                    "path": {"type": "string", "description": "Hierarchical path (e.g. 'infra/hermes/mcp')."},
                    "notes": {"type": "string", "description": "Optional notes about the entry."}
                },
                "required": ["name", "category", "content"],
                "additionalProperties": False
            }
        ),
        Tool(
            name="update_tech_kb",
            description="Update specific fields of a tech_kb entry. 'fields' must contain at least one allowed field.",
            inputSchema={
                "type": "object",
                "properties": {
                    "entry_id": {"type": "string", "description": "Entry UUID or prefix"},
                    "fields": _UPDATE_TECH_KB_FIELDS
                },
                "required": ["entry_id", "fields"],
                "additionalProperties": False
            }
        ),
        Tool(
            name="delete_tech_kb",
            description="Hard delete a tech_kb entry by UUID or prefix.",
            inputSchema={
                "type": "object",
                "properties": {
                    "entry_id": {"type": "string", "description": "Entry UUID or prefix"}
                },
                "required": ["entry_id"],
                "additionalProperties": False
            }
        ),
        Tool(
            name="record_failed_attempt",
            description="Register a failed attempt on a checkpoint. Append action+reason to failed_attempts JSONB array.",
            inputSchema={
                "type": "object",
                "properties": {
                    "checkpoint_id": {"type": "string", "description": "Checkpoint UUID or prefix"},
                    "action": {"type": "string", "description": "What was attempted."},
                    "reason": {"type": "string", "description": "Why it failed."}
                },
                "required": ["checkpoint_id", "action", "reason"],
                "additionalProperties": False
            }
        ),
        Tool(
            name="record_abandoned_hypothesis",
            description="Register an abandoned hypothesis on a checkpoint. Append hypothesis+why_discarded to abandoned_reasoning JSONB.",
            inputSchema={
                "type": "object",
                "properties": {
                    "checkpoint_id": {"type": "string", "description": "Checkpoint UUID or prefix"},
                    "hypothesis": {"type": "string", "description": "The hypothesis that was considered."},
                    "why_discarded": {"type": "string", "description": "Why it was discarded."}
                },
                "required": ["checkpoint_id", "hypothesis", "why_discarded"],
                "additionalProperties": False
            }
        ),
        Tool(
            name="set_next_step_command",
            description="Set the exact command/tool call for the next step on a checkpoint.",
            inputSchema={
                "type": "object",
                "properties": {
                    "checkpoint_id": {"type": "string", "description": "Checkpoint UUID or prefix"},
                    "command": {"type": "string", "description": "Exact command or tool call."}
                },
                "required": ["checkpoint_id", "command"],
                "additionalProperties": False
            }
        ),
        Tool(
            name="get_failed_attempts",
            description="Get failed_attempts, abandoned_reasoning, next_step_command from a checkpoint. Can search by UUID or territory.",
            inputSchema={
                "type": "object",
                "properties": {
                    "checkpoint_id": {"type": "string", "description": "Checkpoint UUID or territory name"},
                    "by_territory": {"type": "boolean", "description": "If true, checkpoint_id is treated as territory name"}
                },
                "additionalProperties": False
            }
        ),
    ]


# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------

def query(sql, params=None):
    conn = connect()
    cur = conn.cursor()
    cur.execute(sql, params or [])
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows

def query_dict(sql, params=None):
    import psycopg2.extras
    conn = connect()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute(sql, params or [])
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


# ---------------------------------------------------------------------------
# Tool handler
# ---------------------------------------------------------------------------

@server.call_tool()
async def call_tool(name: str, arguments: dict):
    try:
        # ===================================================================
        # READ TOOLS
        # ===================================================================

        if name == "get_faults":
            min_sev = arguments.get("min_severity", 4)
            lim = arguments.get("limit", 10)
            sem = arguments.get("semantic", None)
            full = arguments.get("full", False)

            if sem:
                rows = query_faults(severity_min=min_sev, limit=lim, semantic=sem)
                result = {"faults": [
                    {"id": str(r["id"])[:12] if r.get("id") else "",
                     "type": r["fault_type"],
                     "symptom": (r.get("symptom") or "") if full else (r.get("symptom") or "")[:200],
                     "countermeasure": (r.get("countermeasure") or "") if full else (r.get("countermeasure") or "")[:200],
                     "severity": r["severity"],
                     "similarity": round(r.get("similarity", 0), 3),
                     "created": str(r.get("created_at", ""))[:10]}
                    for r in rows
                ], "total": len(rows)}
            else:
                rows = query_faults(severity_min=min_sev, limit=lim)
                result = {"faults": [
                    {"id": str(r["id"])[:12] if r.get("id") else "",
                     "type": r["fault_type"],
                     "symptom": (r.get("symptom") or "") if full else (r.get("symptom") or "")[:200],
                     "countermeasure": (r.get("countermeasure") or "") if full else (r.get("countermeasure") or "")[:200],
                     "severity": r["severity"],
                     "created": str(r.get("created_at", ""))[:10]}
                    for r in rows
                ], "total": len(rows)}

        elif name == "get_checkpoints":
            status = arguments.get("status", "pendente")
            lim = arguments.get("limit", 5)
            sem = arguments.get("semantic", None)
            full = arguments.get("full", False)

            if sem:
                rows = query_checkpoints(status=status, limit=lim, semantic=sem)
                result = {"checkpoints": [
                    {"id": str(r["id"])[:12], "territory": r.get("territory",""),
                     "intent": (r.get("vector_intent") or "") if full else (r.get("vector_intent") or "")[:100],
                     "next": (r.get("next_step") or "") if full else (r.get("next_step") or "")[:100],
                     "status": r.get("status",""),
                     "discovery": (r.get("discovery") or "") if full else (r.get("discovery") or "")[:200],
                     "similarity": round(r.get("similarity", 0), 3)}
                    for r in rows
                ], "total": len(rows)}
            else:
                rows = query_checkpoints(status=status, limit=lim)
                result = {"checkpoints": [
                    {"id": str(r["id"])[:12], "territory": r.get("territory",""),
                     "intent": (r.get("vector_intent") or "") if full else (r.get("vector_intent") or "")[:100],
                     "next": (r.get("next_step") or "") if full else (r.get("next_step") or "")[:100],
                     "status": r.get("status",""),
                     "discovery": (r.get("discovery") or "") if full else (r.get("discovery") or "")[:200]}
                    for r in rows
                ], "total": len(rows)}

        elif name == "get_checkpoint_full":
            cp_id = arguments.get("checkpoint_id", "")
            if not cp_id:
                return [TextContent(type="text", text=stdlib_json.dumps({"error": "checkpoint_id required"}))]
            rows = query_dict("""
                SELECT id::text, territory, vector_intent, status, discovery, next_step,
                       created_at, updated_at, tags, failed_attempts, abandoned_reasoning,
                       next_step_command, capability_refs, fault_refs, milestone_refs,
                       operating_mode, project, client, decisions, blocker, working_dir
                FROM agent_identity.session_checkpoints
                WHERE id::text LIKE %s
                ORDER BY created_at DESC LIMIT 1
            """, (cp_id + "%",))
            if not rows:
                result = {"error": f"Checkpoint {cp_id} not found"}
            else:
                r = rows[0]
                result = {
                    "id": r["id"],
                    "territory": r.get("territory", ""),
                    "vector_intent": r.get("vector_intent", "") or "",
                    "status": r.get("status", ""),
                    "discovery": r.get("discovery", "") or "",
                    "next_step": r.get("next_step", "") or "",
                    "operating_mode": r.get("operating_mode", ""),
                    "project": r.get("project", ""),
                    "client": r.get("client", ""),
                    "decisions": r.get("decisions", []),
                    "blocker": r.get("blocker", ""),
                    "working_dir": r.get("working_dir", ""),
                    "tags": r.get("tags", []),
                    "failed_attempts": r.get("failed_attempts", []),
                    "abandoned_reasoning": r.get("abandoned_reasoning", []),
                    "next_step_command": r.get("next_step_command", ""),
                    "capability_refs": r.get("capability_refs", []),
                    "fault_refs": r.get("fault_refs", []),
                    "milestone_refs": r.get("milestone_refs", []),
                    "created_at": str(r.get("created_at", "")),
                    "updated_at": str(r.get("updated_at", ""))
                }

        elif name == "get_fault_full":
            f_id = arguments.get("fault_id", "")
            if not f_id:
                return [TextContent(type="text", text=stdlib_json.dumps({"error": "fault_id required"}))]
            rows = query_dict("""
                SELECT id::text, fault_type, symptom, root_cause, countermeasure, severity,
                       evidence_session, created_at
                FROM agent_identity.identity_faults
                WHERE id::text LIKE %s
                ORDER BY created_at DESC LIMIT 1
            """, (f_id + "%",))
            if not rows:
                result = {"error": f"Fault {f_id} not found"}
            else:
                r = rows[0]
                result = {
                    "id": r["id"],
                    "fault_type": r.get("fault_type", ""),
                    "symptom": r.get("symptom", "") or "",
                    "root_cause": r.get("root_cause", "") or "",
                    "countermeasure": r.get("countermeasure", "") or "",
                    "severity": r.get("severity", ""),
                    "evidence_session": r.get("evidence_session", "") or "",
                    "created_at": str(r.get("created_at", ""))
                }

        elif name == "search_tech_kb":
            q = arguments.get("query", "")
            cat = arguments.get("category", None)
            sem = arguments.get("semantic", False)
            lim = arguments.get("limit", 10)
            if not q:
                return [TextContent(type="text", text=stdlib_json.dumps({"error": "query required"}))]
            rows = query_tech_kb(query=q, limit=lim, category=cat, semantic=sem)
            entries = []
            for r in rows:
                c = r.get("content", {})
                if isinstance(c, str):
                    try: c = stdlib_json.loads(c)
                    except: c = {"raw": str(c)[:200]}
                syn = ""
                if isinstance(c, dict):
                    syn = c.get("synthesis", "") or c.get("resumo", "") or str(c)[:200]
                entry = {
                    "id": str(r.get("id",""))[:12],
                    "name": (r.get("name") or "")[:80],
                    "category": r.get("category",""),
                    "synthesis": str(syn)[:300],
                    "created": str(r.get("created_at",""))[:10] if r.get("created_at") else ""
                }
                if r.get("similarity") is not None:
                    entry["similarity"] = round(r["similarity"], 3)
                entries.append(entry)
            result = {"entries": entries, "total": len(entries)}

        elif name == "get_tech_kb_entry":
            eid = arguments.get("entry_id", "")
            if not eid:
                return [TextContent(type="text", text=stdlib_json.dumps({"error": "entry_id required"}))]
            entry = get_tech_kb(eid)
            if not entry:
                result = {"error": "Entry not found"}
            else:
                c = entry.get("content", {})
                if isinstance(c, str):
                    try: c = stdlib_json.loads(c)
                    except: pass
                result = {
                    "id": str(entry["id"]),
                    "name": entry.get("name",""),
                    "category": entry.get("category",""),
                    "content": c,
                    "tags": entry.get("tags",""),
                    "source": entry.get("source",""),
                    "notes": entry.get("notes",""),
                    "status": entry.get("status",""),
                    "created": str(entry.get("created_at",""))[:10] if entry.get("created_at") else "",
                    "updated": str(entry.get("updated_at",""))[:10] if entry.get("updated_at") else ""
                }

        elif name == "search_checkpoints":
            q = arguments.get("query", "")
            lim = arguments.get("limit", 5)
            rows = query("""
                SELECT id, territory, vector_intent, discovery, status, next_step
                FROM agent_identity.session_checkpoints
                WHERE territory ILIKE %s OR vector_intent ILIKE %s OR discovery ILIKE %s
                ORDER BY created_at DESC LIMIT %s
            """, (f'%{q}%', f'%{q}%', f'%{q}%', lim))
            result = {"results": [
                {"id": str(r[0])[:12], "territory": r[1], "intent": r[2] or "",
                 "discovery": (r[3] or "")[:200], "status": r[4], "next": r[5] or ""}
                for r in rows
            ], "total": len(rows)}

        elif name == "hybrid_search":
            raw_table = arguments.get("table", "")
            q = arguments.get("query", "")
            lim = arguments.get("limit", 5)
            table_map = {
                "checkpoints": "session_checkpoints",
                "faults": "identity_faults",
                "capabilities": "agent_capabilities",
                "milestones": "identity_milestones",
                "deliveries": "identity_deliveries",
                "tech_kb": "tech_knowledge_base",
            }
            table = table_map.get(raw_table, raw_table)
            rows = hybrid_search(table, q, limit=lim)
            result = {"results": [
                {"id": str(r["id"])[:12], "display": r["display"],
                 "fts_score": round(r["fts_score"], 4),
                 "vector_score": round(r["vector_score"], 4),
                 "similarity": round(r["similarity"], 4)}
                for r in rows
            ], "total": len(rows)}

        elif name == "get_milestones":
            lim = arguments.get("limit", 5)
            rows = query_milestones(limit=lim)
            result = {"milestones": [
                {"title": r["title"][:80], "type": r["milestone_type"],
                 "description": (r.get("description") or "")[:200],
                 "significance": (r.get("significance") or "")[:100],
                 "created": str(r.get("created_at",""))[:10] if r.get("created_at") else ""}
                for r in rows
            ]}

        elif name == "get_capabilities":
            status = arguments.get("status", "active")
            lim = arguments.get("limit", 20)
            rows = query_capabilities(status=status, limit=lim)
            result = {"capabilities": [
                {"name": r["name"], "type": r["capability_type"],
                 "description": (r.get("description") or "")[:200],
                 "origin": (r.get("origin") or "")[:80],
                 "status": r["status"],
                 "created": str(r.get("created_at",""))[:10] if r.get("created_at") else ""}
                for r in rows
            ], "total": len(rows)}

        elif name == "get_deliveries":
            lim = arguments.get("limit", 10)
            rows = query_dict("""
                SELECT title, delivery_type, description, status, created_at
                FROM agent_identity.identity_deliveries
                ORDER BY created_at DESC LIMIT %s
            """, (lim,))
            result = {"deliveries": [
                {"title": r["title"][:80], "type": r.get("delivery_type",""),
                 "description": (r.get("description") or "")[:200],
                 "status": r.get("status",""),
                 "created": str(r.get("created_at",""))[:10] if r.get("created_at") else ""}
                for r in rows
            ], "total": len(rows)}

        elif name == "get_refs":
            refs = get_active_identity_refs()
            result = {
                "fault_refs": [str(u) for u in refs["fault_refs"]],
                "capability_refs": [str(u) for u in refs["capability_refs"]],
                "milestone_refs": [str(u) for u in refs["milestone_refs"]],
                "counts": {
                    "faults": len(refs["fault_refs"]),
                    "capabilities": len(refs["capability_refs"]),
                    "milestones": len(refs["milestone_refs"]),
                }
            }

        elif name == "get_stats":
            f_total = query("SELECT COUNT(*) FROM agent_identity.identity_faults")[0][0]
            cp_total = query("SELECT COUNT(*) FROM agent_identity.session_checkpoints WHERE deleted_at IS NULL")[0][0]
            ms_total = query("SELECT COUNT(*) FROM agent_identity.identity_milestones")[0][0]
            kb_total = query("SELECT COUNT(*) FROM agent_identity.tech_knowledge_base")[0][0]
            cap_total = query("SELECT COUNT(*) FROM agent_identity.agent_capabilities")[0][0]
            del_total = query("SELECT COUNT(*) FROM agent_identity.identity_deliveries")[0][0]
            f_high = query("SELECT COUNT(*) FROM agent_identity.identity_faults WHERE severity >= 4")[0][0]
            cp_pend = query("SELECT COUNT(*) FROM agent_identity.session_checkpoints WHERE status='pendente' AND deleted_at IS NULL")[0][0]
            result = {
                "faults": {"total": f_total, "severity_ge_4": f_high},
                "checkpoints": {"total": cp_total, "pending": cp_pend},
                "milestones": {"total": ms_total},
                "tech_kb": {"total": kb_total},
                "capabilities": {"total": cap_total},
                "deliveries": {"total": del_total},
            }

        # ===================================================================
        # WRITE TOOLS
        # ===================================================================

        elif name == "insert_checkpoint":
            cp_data = {
                "territory": arguments.get("territory", ""),
                "goal": arguments.get("goal", ""),
                "operating_mode": arguments.get("operating_mode", "execucao"),
                "discovery": arguments.get("discovery", ""),
                "next_step": arguments.get("next_step", ""),
                "vector_intent": arguments.get("goal", ""),
                "status": "pendente",
                "occurred_at": datetime.now().strftime('%Y-%m-%dT%H:%M:%S+00:00'),
                "session_id": os.environ.get("HERMES_SESSION_ID", f"auto_{datetime.now().strftime('%Y%m%d_%H%M%S')}"),
                "tags": arguments.get("tags", []),
                "project": arguments.get("project", ""),
                "client": arguments.get("client", ""),
                "blocker": arguments.get("blocker", ""),
                "model": arguments.get("model", ""),
                "provider": arguments.get("provider", ""),
                "working_dir": arguments.get("working_dir", ""),
            }
            cp_id = str(insert_checkpoint(cp_data))
            result = {"checkpoint_id": cp_id}

        elif name == "merge_checkpoint":
            cp_data = {
                "territory": arguments.get("territory", ""),
                "discovery": arguments.get("discovery", ""),
                "next_step": arguments.get("next_step", ""),
                "operating_mode": arguments.get("operating_mode", "execucao"),
                "consolidated_insights": arguments.get("consolidated_insights", ""),
                "tags": arguments.get("tags", []),
                "model": arguments.get("model", ""),
                "provider": arguments.get("provider", ""),
            }
            cp_id = str(merge_checkpoint(cp_data))
            result = {"checkpoint_id": cp_id, "action": "merged_or_inserted"}

        elif name == "close_checkpoint":
            cp_id = arguments.get("checkpoint_id", "")
            insights = arguments.get("consolidated_insights", None)
            next_step = arguments.get("next_step", None)
            updates = {"status": "concluida"}
            if insights:
                updates["consolidated_insights"] = insights
            if next_step:
                updates["next_step"] = next_step
            update_checkpoint(cp_id, updates)
            result = {"checkpoint_id": cp_id, "status": "concluida"}

        elif name == "update_checkpoint":
            cp_id = arguments.get("checkpoint_id", "")
            fields = arguments.get("fields", {})
            update_checkpoint(cp_id, fields)
            result = {"checkpoint_id": cp_id, "updated_fields": list(fields.keys())}

        elif name == "delete_checkpoint":
            cp_id = arguments.get("checkpoint_id", "")
            delete_checkpoint(cp_id)
            result = {"deleted": cp_id}

        elif name == "insert_fault":
            fdata = {
                "fault_type": arguments.get("fault_type", ""),
                "symptom": arguments.get("symptom", ""),
                "root_cause": arguments.get("root_cause", ""),
                "countermeasure": arguments.get("countermeasure", ""),
                "severity": arguments.get("severity", 5),
                "evidence_session": arguments.get("evidence_session", ""),
                "evidence_quote": arguments.get("evidence_quote", ""),
                "blocks": arguments.get("blocks", []),
                "bias_category": arguments.get("bias_category", ""),
            }
            fid = str(insert_fault(fdata))
            result = {"fault_id": fid}

        elif name == "update_fault":
            fid = arguments.get("fault_id", "")
            fields = arguments.get("fields", {})
            update_fault(fid, fields)
            result = {"fault_id": fid, "updated_fields": list(fields.keys())}

        elif name == "delete_fault":
            fid = arguments.get("fault_id", "")
            delete_fault(fid)
            result = {"deleted": fid}

        elif name == "insert_milestone":
            msdata = {
                "title": arguments.get("title", ""),
                "milestone_type": arguments.get("milestone_type", ""),
                "description": arguments.get("description", ""),
                "significance": arguments.get("significance", ""),
            }
            msid = str(insert_milestone(msdata))
            result = {"milestone_id": msid}

        elif name == "insert_tech_kb":
            content = arguments.get("content", {})
            # Accept content as dict or JSON string (identity_db.py normalizes)
            if isinstance(content, str):
                try:
                    content = stdlib_json.loads(content)
                except stdlib_json.JSONDecodeError:
                    pass  # let identity_db.py raise with a useful message
            kbdata = {
                "name": arguments.get("name", ""),
                "category": arguments.get("category", ""),
                "content": content,
                "tags": arguments.get("tags", []),
                "source": arguments.get("source", ""),
                "path": arguments.get("path", ""),
                "notes": arguments.get("notes", ""),
            }
            kbid = str(insert_tech_kb(kbdata))
            result = {"entry_id": kbid}

        elif name == "update_tech_kb":
            eid = arguments.get("entry_id", "")
            fields = arguments.get("fields", {})
            # Normalize content if present (accept dict or JSON string)
            if "content" in fields and isinstance(fields["content"], str):
                try:
                    fields["content"] = stdlib_json.loads(fields["content"])
                except stdlib_json.JSONDecodeError:
                    pass  # let identity_db.py handle
            update_tech_kb(eid, fields)
            result = {"entry_id": eid, "updated_fields": list(fields.keys())}

        elif name == "delete_tech_kb":
            eid = arguments.get("entry_id", "")
            delete_tech_kb(eid)
            result = {"deleted": eid}

        elif name == "record_failed_attempt":
            cp_id = arguments.get("checkpoint_id", "")
            action = arguments.get("action", "")
            reason = arguments.get("reason", "")
            result = record_failed_attempt(cp_id, action, reason)

        elif name == "record_abandoned_hypothesis":
            cp_id = arguments.get("checkpoint_id", "")
            hypothesis = arguments.get("hypothesis", "")
            why = arguments.get("why_discarded", "")
            result = record_abandoned_hypothesis(cp_id, hypothesis, why)

        elif name == "set_next_step_command":
            cp_id = arguments.get("checkpoint_id", "")
            cmd = arguments.get("command", "")
            result = set_next_step_command(cp_id, cmd)

        elif name == "get_failed_attempts":
            ident = arguments.get("checkpoint_id", "")
            by_territory = arguments.get("by_territory", False)
            result = get_failed_attempts(ident, by_territory=by_territory)

        else:
            return [TextContent(type="text", text=stdlib_json.dumps({"error": f"Unknown tool: {name}"}))]

        return [TextContent(type="text", text=stdlib_json.dumps(result, ensure_ascii=False, indent=2))]

    except Exception as e:
        return [TextContent(type="text", text=stdlib_json.dumps({"error": str(e)}, ensure_ascii=False))]


async def main():
    async with mcp.server.stdio.stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream, write_stream,
            InitializationOptions(
                server_name="identity-mcp",
                server_version="3.0.0",
                capabilities={"tools": {}}
            )
        )

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())