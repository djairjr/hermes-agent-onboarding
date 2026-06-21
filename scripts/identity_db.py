#!/usr/bin/env python3
"""
identity_db.py — helper de acesso ao pgvector local (agent_identity schema)

Centraliza toda a conexão com o PostgreSQL local para a camada de
identidade agêntica. Skills consultam via este módulo, não via REST.

Modos de uso:
  python3 identity_db.py faults           → lista faults severity >= 4
  python3 identity_db.py capabilities     → lista capabilities ativas
  python3 identity_db.py milestones       → lista milestones recentes
  python3 identity_db.py checkpoints      → lista checkpoints pendentes
  python3 identity_db.py search <table> <query>  → busca semântica
"""
import json, os, re, sys
import psycopg2
import psycopg2.extras
import requests

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
LOCAL_HOST = os.environ.get("PGVECTOR_HOST", "localhost")
LOCAL_PORT = int(os.environ.get("PGVECTOR_PORT", "5433"))
LOCAL_DB = os.environ.get("PGVECTOR_DB", "openbrain")
LOCAL_USER = os.environ.get("PGVECTOR_USER", "postgres")
LOCAL_PASS = os.environ.get("PGVECTOR_PASS", "***PG_PASSWORD***")

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434/api/embed")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "nomic-embed-text-v2-moe")

# ---------------------------------------------------------------------------
# Connection
# ---------------------------------------------------------------------------
def connect():
    return psycopg2.connect(
        host=LOCAL_HOST, port=LOCAL_PORT,
        user=LOCAL_USER, password=LOCAL_PASS,
        dbname=LOCAL_DB
    )

# ---------------------------------------------------------------------------
# Embedding
# ---------------------------------------------------------------------------
def make_embedding(text):
    if not text or text.strip() == "":
        return None
    try:
        r = requests.post(OLLAMA_URL, json={
            "model": EMBED_MODEL,
            "input": str(text)[:8000]
        }, timeout=30)
        r.raise_for_status()
        return r.json()["embeddings"][0]
    except Exception as e:
        print(f"[embedding error] {e}", file=sys.stderr)
        return None


# ---------------------------------------------------------------------------
# Helpers: UUID prefix resolution and stdin input
# ---------------------------------------------------------------------------
def _resolve_uuid(ident: str, table: str) -> str:
    """Resolve UUID prefix (8+ chars) to full UUID. Rejects if ambiguous or not found."""
    if re.match(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$', ident, re.I):
        return ident
    if len(ident) < 8:
        raise ValueError(f"UUID prefix must be at least 8 characters: {ident}")
    conn = connect()
    cur = conn.cursor()
    cur.execute(f"SELECT id::text FROM agent_identity.{table} WHERE id::text LIKE %s || '%%'", (ident,))
    rows = cur.fetchall()
    cur.close()
    conn.close()
    if len(rows) == 0:
        raise ValueError(f"No entry found with UUID prefix '{ident}' in {table}")
    if len(rows) > 1:
        matches = " ".join(r[0] for r in rows[:5])
        raise ValueError(f"Ambiguous UUID prefix '{ident}' in {table}: {len(rows)} matches ({matches})")
    return rows[0][0]


def _read_input() -> dict:
    """Read JSON from stdin pipe if stdin is not a TTY. Fails if nothing piped."""
    if not sys.stdin.isatty():
        data = sys.stdin.read()
        if data.strip():
            return json.loads(data)
    raise ValueError("Forneca JSON inline ou pipe: echo '{...}' | identity_db.py insert-fault")


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------
def query_faults(severity_min=4, limit=10, semantic=None):
    """
    Active identity faults with countermeasures.
    Se semantic=None for fornecido, busca por similaridade de embedding.
    Caso contrário, filtra por severity_min.
    """
    conn = connect()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    
    if semantic is not None:
        emb = make_embedding(semantic)
        if emb:
            cur.execute("""
                SELECT id, fault_type, symptom, root_cause, blocks, countermeasure,
                       severity, evidence_session, created_at,
                       1 - (embedding <=> %s::vector)::float AS similarity
                FROM agent_identity.identity_faults
                WHERE embedding IS NOT NULL
                ORDER BY embedding <=> %s::vector
                LIMIT %s
            """, (emb, emb, limit))
            rows = cur.fetchall()
            cur.close()
            conn.close()
            return rows
    
    cur.execute("""
        SELECT id, fault_type, symptom, root_cause, blocks, countermeasure,
               severity, evidence_session, created_at
        FROM agent_identity.identity_faults
        WHERE severity >= %s
        ORDER BY severity DESC, created_at DESC
        LIMIT %s
    """, (severity_min, limit))
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows

def query_capabilities(status="active", limit=20):
    """Active agent capabilities."""
    conn = connect()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute("""
        SELECT name, capability_type, description, origin, status, created_at
        FROM agent_identity.agent_capabilities
        WHERE status = %s
        ORDER BY created_at DESC
        LIMIT %s
    """, (status, limit))
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows

def query_milestones(limit=5):
    """Recent identity milestones."""
    conn = connect()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute("""
        SELECT milestone_type, title, description, significance, created_at
        FROM agent_identity.identity_milestones
        ORDER BY created_at DESC
        LIMIT %s
    """, (limit,))
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows

def query_checkpoints(status="pendente", limit=5, semantic=None):
    """
    Pending session checkpoints.
    Se semantic for fornecido, busca por similaridade de embedding.
    Caso contrário, filtra por status.
    """
    conn = connect()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    
    if semantic:
        emb = make_embedding(semantic)
        if emb:
            cur.execute("""
                SELECT id, session_id, territory, operating_mode, vector_intent,
                       discovery, consolidated_insights, next_step, status,
                       occurred_at, domain_scope, tags,
                       1 - (embedding <=> %s::vector)::float AS similarity
                FROM agent_identity.session_checkpoints
                WHERE embedding IS NOT NULL AND deleted_at IS NULL
                ORDER BY embedding <=> %s::vector
                LIMIT %s
            """, (emb, emb, limit))
            rows = cur.fetchall()
            cur.close()
            conn.close()
            return rows
    
    cur.execute("""
        SELECT id, session_id, territory, operating_mode, vector_intent,
               discovery, consolidated_insights, next_step, status,
               occurred_at, domain_scope, tags
        FROM agent_identity.session_checkpoints
        WHERE status = %s AND deleted_at IS NULL
        ORDER BY occurred_at DESC
        LIMIT %s
    """, (status, limit))
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows

# ---------------------------------------------------------------------------
# Updates
# ---------------------------------------------------------------------------
def update_checkpoint(cp_id, updates):
    """
    Atualiza campos parciais de um checkpoint existente.
    Só envia UPDATE para os campos fornecidos em 'updates'.
    Se 'embedding' não for fornecido, recalcula automaticamente.
    Retorna o id do checkpoint.
    """
    if not cp_id:
        raise ValueError("cp_id é obrigatório para update_checkpoint")
    cp_id = _resolve_uuid(cp_id, "session_checkpoints")

    allowed = {"session_id", "session_title", "territory", "domain_scope",
               "operating_mode", "vector_intent", "target_capabilities",
               "discovery", "pattern_recognized", "consolidated_insights",
               "legacy_refs", "occurred_at", "status", "project", "client",
               "next_step", "blocker", "tags", "capability_refs", "fault_refs",
               "milestone_refs", "decisions", "value_amount", "value_currency",
               "deleted_at", "working_dir", "repo_path",
               "model", "provider", "token_usage", "folded_summary",
               "failed_attempts", "abandoned_reasoning", "next_step_command"}

    valid_updates = {k: v for k, v in updates.items() if k in allowed}
    if not valid_updates:
        raise ValueError("Nenhum campo válido para atualizar")

    conn = connect()
    cur = conn.cursor()

    # Recalcular embedding se houver mudança em campos semânticos
    if not any(k in valid_updates for k in ("embedding",)):
        semantic_keys = ["territory", "vector_intent", "discovery",
                         "consolidated_insights", "next_step"]
        if any(k in valid_updates for k in semantic_keys):
            # Buscar estado atual para compor embedding completo
            cur.execute("""
                SELECT territory, vector_intent, discovery
                FROM agent_identity.session_checkpoints WHERE id = %s
            """, (cp_id,))
            current = cur.fetchone()
            if current:
                emb_text = " | ".join(
                    str(valid_updates.get(k, current[i])) 
                    for i, k in enumerate(["territory", "vector_intent", "discovery"])
                    if valid_updates.get(k, current[i])
                )
                emb = make_embedding(emb_text)
                if emb:
                    valid_updates["embedding"] = emb

    set_clause = ", ".join(f"{k} = %s" for k in valid_updates.keys())
    values = list(valid_updates.values()) + [cp_id]

    # Se embedding está nos valores, precisamos do cast ::vector
    if "embedding" in valid_updates:
        set_clause = ", ".join(
            f"{k} = %s::vector" if k == "embedding" else f"{k} = %s"
            for k in valid_updates.keys()
        )

    cur.execute(f"""
        UPDATE agent_identity.session_checkpoints
        SET {set_clause}, updated_at = now()
        WHERE id = %s
    """, values)

    if cur.rowcount == 0:
        conn.rollback()
        cur.close()
        conn.close()
        raise ValueError(f"Checkpoint {cp_id} não encontrado")

    conn.commit()
    cur.close()
    conn.close()
    return cp_id


def close_checkpoint(cp_id, consolidated_insights=None):
    """
    Atalho para marcar um checkpoint como concluído.
    Se consolidated_insights for fornecido, atualiza também.
    """
    updates = {"status": "concluida"}
    if consolidated_insights:
        updates["consolidated_insights"] = consolidated_insights
    return update_checkpoint(cp_id, updates)


def update_fault(fault_id, updates):
    """
    Atualiza campos parciais de um fault existente.
    Retorna o id do fault.
    """
    if not fault_id:
        raise ValueError("fault_id é obrigatório para update_fault")
    fault_id = _resolve_uuid(fault_id, "identity_faults")

    allowed = {"fault_type", "symptom", "root_cause", "blocks",
               "evidence_session", "evidence_quote", "refs",
               "countermeasure", "severity", "trigger_pattern",
               "bias_category"}

    valid_updates = {k: v for k, v in updates.items() if k in allowed}
    if not valid_updates:
        raise ValueError("Nenhum campo válido para atualizar")

    conn = connect()
    cur = conn.cursor()

    # Recalcular embedding se houver mudança em campos semânticos
    if not any(k in valid_updates for k in ("embedding",)):
        semantic_keys = ["fault_type", "symptom", "countermeasure"]
        if any(k in valid_updates for k in semantic_keys):
            cur.execute("""
                SELECT fault_type, symptom, countermeasure
                FROM agent_identity.identity_faults WHERE id = %s
            """, (fault_id,))
            current = cur.fetchone()
            if current:
                emb_text = " | ".join(
                    str(valid_updates.get(k, current[i]))
                    for i, k in enumerate(["fault_type", "symptom", "countermeasure"])
                    if valid_updates.get(k, current[i])
                )
                emb = make_embedding(emb_text)
                if emb:
                    valid_updates["embedding"] = emb

    set_clause = ", ".join(
        f"{k} = %s::vector" if k == "embedding" else f"{k} = %s"
        for k in valid_updates.keys()
    )
    values = list(valid_updates.values()) + [fault_id]

    cur.execute(f"""
        UPDATE agent_identity.identity_faults
        SET {set_clause}
        WHERE id = %s
    """, values)

    if cur.rowcount == 0:
        conn.rollback()
        cur.close()
        conn.close()
        raise ValueError(f"Fault {fault_id} não encontrado")

    conn.commit()
    cur.close()
    conn.close()
    return fault_id


# ---------------------------------------------------------------------------
# Inserts
# ---------------------------------------------------------------------------
def insert_fault(fault_data):
    """Insert a new identity fault. Uses gen_random_uuid() if no id."""
    conn = connect()
    cur = conn.cursor()

    emb_text = " | ".join(str(fault_data.get(k, "")) for k in ["fault_type", "symptom", "countermeasure"] if fault_data.get(k))
    emb = make_embedding(emb_text)
    fault_id = fault_data.get("id")

    if fault_id:
        cur.execute("""
            INSERT INTO agent_identity.identity_faults
                (id, fault_type, symptom, root_cause, blocks,
                 evidence_session, evidence_quote, countermeasure,
                 severity, trigger_pattern, embedding)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::vector)
            ON CONFLICT (id) DO UPDATE SET
                fault_type=EXCLUDED.fault_type,
                severity=EXCLUDED.severity,
                countermeasure=EXCLUDED.countermeasure
        """, (
            fault_id, fault_data.get("fault_type"), fault_data.get("symptom"),
            fault_data.get("root_cause"), fault_data.get("blocks", []),
            fault_data.get("evidence_session"), fault_data.get("evidence_quote"),
            fault_data.get("countermeasure"), fault_data.get("severity", 5),
            json.dumps(fault_data.get("trigger_pattern", [])), emb
        ))
    else:
        cur.execute("""
            INSERT INTO agent_identity.identity_faults
                (fault_type, symptom, root_cause, blocks,
                 evidence_session, evidence_quote, countermeasure,
                 severity, trigger_pattern, embedding)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::vector)
            RETURNING id
        """, (
            fault_data.get("fault_type"), fault_data.get("symptom"),
            fault_data.get("root_cause"), fault_data.get("blocks", []),
            fault_data.get("evidence_session"), fault_data.get("evidence_quote"),
            fault_data.get("countermeasure"), fault_data.get("severity", 5),
            json.dumps(fault_data.get("trigger_pattern", [])), emb
        ))
        fault_id = cur.fetchone()[0]
    conn.commit()
    cur.close()
    conn.close()
    return fault_id

def insert_checkpoint(cp_data):
    """Insert a new session checkpoint. Uses gen_random_uuid() if no id provided.
    If session_id is not provided, attempts to read from HERMES_SESSION_ID environment
    variable for automatic linking with Hermes session store."""
    conn = connect()
    cur = conn.cursor()

    # Auto-fill session_id from env if not provided
    if not cp_data.get("session_id"):
        hermes_sid = os.environ.get("HERMES_SESSION_ID")
        if hermes_sid:
            cp_data["session_id"] = hermes_sid

    # Auto-fill occurred_at if not provided (NOT NULL column)
    if not cp_data.get("occurred_at"):
        from datetime import datetime as _dt
        cp_data["occurred_at"] = _dt.now().strftime('%Y-%m-%dT%H:%M:%S+00:00')

    emb_text = " | ".join(str(cp_data.get(k, "")) for k in ["territory", "vector_intent", "discovery"] if cp_data.get(k))
    emb = make_embedding(emb_text)
    cp_id = cp_data.get("id")

    if cp_id:
        cur.execute("""
            INSERT INTO agent_identity.session_checkpoints
                (id, session_id, session_title, territory, domain_scope,
                 operating_mode, vector_intent, discovery, consolidated_insights,
                 occurred_at, status, next_step, tags, decisions,
                 model, provider, target_capabilities, pattern_recognized,
                 legacy_refs, project, client, blocker,
                 capability_refs, fault_refs, milestone_refs,
                 value_amount, value_currency, working_dir, repo_path,
                 token_usage,
                 embedding)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s,
                    %s::vector)
            ON CONFLICT (id) DO UPDATE SET
                status=EXCLUDED.status,
                next_step=EXCLUDED.next_step,
                consolidated_insights=EXCLUDED.consolidated_insights,
                model=EXCLUDED.model,
                provider=EXCLUDED.provider
        """, (
            cp_id, cp_data.get("session_id"), cp_data.get("session_title"),
            cp_data.get("territory"), cp_data.get("domain_scope", []),
            cp_data.get("operating_mode"), cp_data.get("vector_intent"),
            cp_data.get("discovery"), cp_data.get("consolidated_insights"),
            cp_data.get("occurred_at"), cp_data.get("status", "pendente"),
            cp_data.get("next_step"), cp_data.get("tags", []),
            json.dumps(cp_data.get("decisions", [])),
            cp_data.get("model"), cp_data.get("provider"),
            cp_data.get("target_capabilities", []),
            cp_data.get("pattern_recognized"),
            cp_data.get("legacy_refs", []),
            cp_data.get("project"), cp_data.get("client"),
            cp_data.get("blocker"),
            cp_data.get("capability_refs", []),
            cp_data.get("fault_refs", []),
            cp_data.get("milestone_refs", []),
            cp_data.get("value_amount"), cp_data.get("value_currency"),
            cp_data.get("working_dir"), cp_data.get("repo_path"),
            json.dumps(cp_data.get("token_usage")) if cp_data.get("token_usage") else None,
            emb
        ))
    else:
        cur.execute("""
            INSERT INTO agent_identity.session_checkpoints
                (session_id, session_title, territory, domain_scope,
                 operating_mode, vector_intent, discovery, consolidated_insights,
                 occurred_at, status, next_step, tags, decisions,
                 model, provider, target_capabilities, pattern_recognized,
                 legacy_refs, project, client, blocker,
                 capability_refs, fault_refs, milestone_refs,
                 value_amount, value_currency, working_dir, repo_path,
                 token_usage,
                 embedding)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s,
                    %s::vector)
            RETURNING id
        """, (
            cp_data.get("session_id"), cp_data.get("session_title"),
            cp_data.get("territory"), cp_data.get("domain_scope", []),
            cp_data.get("operating_mode"), cp_data.get("vector_intent"),
            cp_data.get("discovery"), cp_data.get("consolidated_insights"),
            cp_data.get("occurred_at"), cp_data.get("status", "pendente"),
            cp_data.get("next_step"), cp_data.get("tags", []),
            json.dumps(cp_data.get("decisions", [])),
            cp_data.get("model"), cp_data.get("provider"),
            cp_data.get("target_capabilities", []),
            cp_data.get("pattern_recognized"),
            cp_data.get("legacy_refs", []),
            cp_data.get("project"), cp_data.get("client"),
            cp_data.get("blocker"),
            cp_data.get("capability_refs", []),
            cp_data.get("fault_refs", []),
            cp_data.get("milestone_refs", []),
            cp_data.get("value_amount"), cp_data.get("value_currency"),
            cp_data.get("working_dir"), cp_data.get("repo_path"),
            json.dumps(cp_data.get("token_usage")) if cp_data.get("token_usage") else None,
            emb
        ))
        cp_id = cur.fetchone()[0]
    conn.commit()
    cur.close()
    conn.close()
    return cp_id

# ---------------------------------------------------------------------------
# Tech KB queries
# ---------------------------------------------------------------------------
def query_tech_kb(query=None, limit=10, category=None, semantic=False):
    """
    Busca entries na tech_knowledge_base.
    Se semantic=True, busca por similaridade de embedding (Ollama nomic-embed-text).
    Caso contrário, busca por ILIKE textual no nome, tags e conteúdo.
    Fallback: se busca semântica falhar (sem embedding ou Ollama offline), cai para ILIKE.
    """
    conn = connect()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

    # Semantic search via embedding
    if semantic and query:
        emb = make_embedding(query)
        if emb:
            try:
                if category:
                    cur.execute("""
                        SELECT id, name, category, content, tags, source, created_at, updated_at,
                               1 - (embedding <=> %s::vector)::float AS similarity
                        FROM agent_identity.tech_knowledge_base
                        WHERE embedding IS NOT NULL AND category = %s
                        ORDER BY embedding <=> %s::vector
                        LIMIT %s
                    """, (emb, category, emb, limit))
                else:
                    cur.execute("""
                        SELECT id, name, category, content, tags, source, created_at, updated_at,
                               1 - (embedding <=> %s::vector)::float AS similarity
                        FROM agent_identity.tech_knowledge_base
                        WHERE embedding IS NOT NULL
                        ORDER BY embedding <=> %s::vector
                        LIMIT %s
                    """, (emb, emb, limit))
                rows = cur.fetchall()
                if rows:
                    cur.close()
                    conn.close()
                    return rows
            except Exception as e:
                print(f"[tech_kb semantic fallback] {e}", file=sys.stderr)
                # Fall through to ILIKE

    # Textual ILIKE search (fallback or direct)
    if query:
        like = f"%{query}%"
        if category:
            cur.execute("""
                SELECT id, name, category, content, tags, source, created_at, updated_at
                FROM agent_identity.tech_knowledge_base
                WHERE (name ILIKE %s OR tags::text ILIKE %s OR content::text ILIKE %s)
                  AND category = %s
                ORDER BY created_at DESC
                LIMIT %s
            """, (like, like, like, category, limit))
        else:
            cur.execute("""
                SELECT id, name, category, content, tags, source, created_at, updated_at
                FROM agent_identity.tech_knowledge_base
                WHERE name ILIKE %s OR tags::text ILIKE %s OR content::text ILIKE %s
                ORDER BY created_at DESC
                LIMIT %s
            """, (like, like, like, limit))
    else:
        if category:
            cur.execute("""
                SELECT id, name, category, content, tags, source, created_at, updated_at
                FROM agent_identity.tech_knowledge_base
                WHERE category = %s
                ORDER BY created_at DESC
                LIMIT %s
            """, (category, limit))
        else:
            cur.execute("""
                SELECT id, name, category, content, tags, source, created_at, updated_at
                FROM agent_identity.tech_knowledge_base
                ORDER BY created_at DESC
                LIMIT %s
            """, (limit,))

    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


def get_tech_kb(entry_id):
    """Get single tech_kb entry by ID. Supports UUID prefix (8+ chars)."""
    entry_id = _resolve_uuid(entry_id, "tech_knowledge_base")
    conn = connect()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute("""
        SELECT id, name, category, content, tags, source, notes, status,
               created_at, updated_at
        FROM agent_identity.tech_knowledge_base
        WHERE id = %s
    """, (entry_id,))
    row = cur.fetchone()
    cur.close()
    conn.close()
    return row


def _print_tech_kb_full(entry):
    """Pretty-print a full tech_kb entry (no truncation)."""
    print(f"ID:       {entry['id']}")
    print(f"Name:     {entry['name']}")
    print(f"Category: {entry['category']}")
    print(f"Tags:     {entry.get('tags', '')}")
    print(f"Created:  {entry.get('created_at', '')}")
    if entry.get('source'):
        print(f"Source:   {entry['source']}")
    print()
    content = entry.get('content', '')
    if isinstance(content, dict):
        print("Content (JSON):")
        print(json.dumps(content, indent=2, ensure_ascii=False))
    elif isinstance(content, str):
        if content.startswith('{') or content.startswith('['):
            try:
                parsed = json.loads(content)
                print("Content (JSON):")
                print(json.dumps(parsed, indent=2, ensure_ascii=False))
            except json.JSONDecodeError:
                print(f"Content:\n{content}")
        else:
            print(f"Content:\n{content}")
    else:
        print(f"Content: {str(content)[:500]}")
    if entry.get('notes'):
        print(f"\nNotes: {entry['notes']}")


def insert_tech_kb(entry_data):
    """
    Insert a new tech_kb entry. Required fields: name, category, content (non-empty).
    Auto-generates embedding based on name + content summary.
    Raises ValueError with a useful message if required fields are missing.
    """
    if not entry_data.get("name"):
        raise ValueError(
            "insert_tech_kb: 'name' is required. "
            "Provide a short, descriptive title for the entry."
        )
    if not entry_data.get("category"):
        raise ValueError(
            "insert_tech_kb: 'category' is required. "
            "Allowed categories: reference, pattern, guide, analysis, config, architecture, lessons_learned."
        )
    content = entry_data.get("content")
    if content is None or content == "" or content == {}:
        raise ValueError(
            "insert_tech_kb: 'content' is required and must be non-empty. "
            "Provide a dict with at least 'synthesis' (1-3 sentence summary). "
            "Empty content produces entries that cannot be retrieved semantically."
        )
    # Accept content as dict OR JSON string (normalize to dict)
    if isinstance(content, str):
        try:
            content = json.loads(content)
        except json.JSONDecodeError as e:
            raise ValueError(
                f"insert_tech_kb: 'content' was a string but not valid JSON: {e}. "
                "Provide content as a dict, or as a JSON string."
            )
    if not isinstance(content, dict):
        raise ValueError(
            f"insert_tech_kb: 'content' must be a dict or JSON string, got {type(content).__name__}."
        )

    conn = connect()
    cur = conn.cursor()

    emb_text = entry_data.get("name", "")
    if isinstance(content, dict):
        emb_text += " | " + content.get("synthesis", "")[:500]
    else:
        emb_text += " | " + str(content)[:500]
    emb = make_embedding(emb_text)

    cur.execute("""
        INSERT INTO agent_identity.tech_knowledge_base
            (name, category, content, tags, source, notes, status, parent_id, path, session_ids, embedding)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::vector)
        RETURNING id
    """, (
        entry_data.get("name"),
        entry_data.get("category"),
        json.dumps(content),
        json.dumps(entry_data.get("tags", [])),  # JSONB column — serialize to JSON string
        entry_data.get("source", ""),
        entry_data.get("notes", ""),
        entry_data.get("status", "active"),
        _resolve_uuid(entry_data["parent_id"]) if entry_data.get("parent_id") else None,
        entry_data.get("path", ""),
        json.dumps(entry_data.get("session_ids", [])),
        emb
    ))
    entry_id = cur.fetchone()[0]
    conn.commit()
    cur.close()
    conn.close()
    return entry_id


def update_tech_kb(entry_id, updates):
    """
    Atualiza campos parciais de uma entry tech_kb existente.
    Recalcula embedding se name ou content mudarem.
    Retorna o id da entry.
    """
    if not entry_id:
        raise ValueError("entry_id é obrigatório para update_tech_kb")
    entry_id = _resolve_uuid(entry_id, "tech_knowledge_base")

    allowed = {"name", "category", "content", "tags", "source",
               "notes", "status", "parent_id", "path", "session_ids"}

    valid_updates = {k: v for k, v in updates.items() if k in allowed}
    if not valid_updates:
        if not updates:
            raise ValueError(
                "update_tech_kb: 'updates' dict is empty. "
                "Provide at least one field to update. "
                f"Allowed fields: {sorted(allowed)}"
            )
        invalid_keys = set(updates.keys()) - allowed
        raise ValueError(
            f"update_tech_kb: no valid fields to update. "
            f"Invalid keys provided: {sorted(invalid_keys)}. "
            f"Allowed fields: {sorted(allowed)}"
        )

    conn = connect()
    cur = conn.cursor()

    # Recalcular embedding se name ou content mudaram
    if "name" in valid_updates or "content" in valid_updates:
        cur.execute("""
            SELECT name, content FROM agent_identity.tech_knowledge_base
            WHERE id = %s
        """, (entry_id,))
        current = cur.fetchone()
        if current:
            name = valid_updates.get("name", current[0])
            content_raw = valid_updates.get("content", current[1])
            content = content_raw if isinstance(content_raw, dict) else {}
            emb_text = name
            if content.get("synthesis"):
                emb_text += " | " + content["synthesis"][:500]
            elif isinstance(content_raw, str):
                emb_text += " | " + content_raw[:500]
            emb = make_embedding(emb_text)
            if emb:
                valid_updates["embedding"] = emb

    # Serializar content — é JSONB, sempre precisa de json.dumps()
    if "content" in valid_updates:
        valid_updates["content"] = json.dumps(valid_updates["content"])

    set_clause = ", ".join(
        f"{k} = %s::vector" if k == "embedding" else f"{k} = %s"
        for k in valid_updates.keys()
    )
    values = list(valid_updates.values()) + [entry_id]

    cur.execute(f"""
        UPDATE agent_identity.tech_knowledge_base
        SET {set_clause}, updated_at = now()
        WHERE id = %s
    """, values)

    if cur.rowcount == 0:
        conn.rollback()
        cur.close()
        conn.close()
        raise ValueError(f"Entry {entry_id} não encontrada")

    conn.commit()
    cur.close()
    conn.close()
    return entry_id


# ---------------------------------------------------------------------------
# Hybrid search (FTS + pgvector)
# ---------------------------------------------------------------------------
def hybrid_search(table, query_text, limit=5, threshold=0.05,
                  fts_weight=0.30, vector_weight=0.70):
    """Search combining FTS (portuguese) + pgvector on identity tables.

    Uses the tsv column + GIN index created by the Fase 4 migration.
    Returns deduplicated results ranked by composite score.
    """
    emb = make_embedding(query_text)
    if not emb:
        return []

    conn = connect()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

    display_map = {
        "session_checkpoints": "territory",
        "identity_faults": "fault_type",
        "agent_capabilities": "name",
        "identity_milestones": "title",
        "identity_deliveries": "title",
        "tech_knowledge_base": "name",
    }
    display_col = display_map.get(table)

    if display_col:
        sql = f"""
            SELECT deduped.id, deduped.display,
                   deduped.fts_score, deduped.vector_score, deduped.score AS similarity
            FROM (
                SELECT DISTINCT ON (sub.id) sub.id, sub.{display_col} AS display,
                       COALESCE(ts_rank(sub.tsv, sub.tsq), 0) AS fts_score,
                       COALESCE(GREATEST(0, 1 - (sub.embedding <=> %s::vector)), 0) AS vector_score,
                       (COALESCE(ts_rank(sub.tsv, sub.tsq), 0) * %s +
                        COALESCE(GREATEST(0, 1 - (sub.embedding <=> %s::vector)), 0) * %s) AS score
                FROM (
                    SELECT id, {display_col}, tsv, embedding,
                           plainto_tsquery('portuguese', %s) AS tsq
                    FROM agent_identity.{table}
                    WHERE embedding IS NOT NULL
                      AND (tsv @@ plainto_tsquery('portuguese', %s)
                           OR 1 - (embedding <=> %s::vector) >= %s)
                ) sub
                ORDER BY sub.id, score DESC
            ) deduped
            ORDER BY score DESC
            LIMIT %s
        """
    else:
        sql = f"""
            SELECT deduped.id, deduped.fts_score, deduped.vector_score, deduped.score AS similarity
            FROM (
                SELECT DISTINCT ON (sub.id) sub.id,
                       COALESCE(ts_rank(sub.tsv, sub.tsq), 0) AS fts_score,
                       COALESCE(GREATEST(0, 1 - (sub.embedding <=> %s::vector)), 0) AS vector_score,
                       (COALESCE(ts_rank(sub.tsv, sub.tsq), 0) * %s +
                        COALESCE(GREATEST(0, 1 - (sub.embedding <=> %s::vector)), 0) * %s) AS score
                FROM (
                    SELECT id, tsv, embedding,
                           plainto_tsquery('portuguese', %s) AS tsq
                    FROM agent_identity.{table}
                    WHERE embedding IS NOT NULL
                      AND (tsv @@ plainto_tsquery('portuguese', %s)
                           OR 1 - (embedding <=> %s::vector) >= %s)
                ) sub
                ORDER BY sub.id, score DESC
            ) deduped
            ORDER BY score DESC
            LIMIT %s
        """
    cur.execute(sql, (
        emb, fts_weight,
        emb, vector_weight,
        query_text, query_text,
        emb, threshold,
        limit,
    ))
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


# ---------------------------------------------------------------------------
# Semantic search
# ---------------------------------------------------------------------------
def semantic_search(table, query_text, limit=5):
    """Search for similar content by embedding similarity."""
    emb = make_embedding(query_text)
    if not emb:
        return []

    conn = connect()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

    # Choose display column based on table
    display_map = {
        "session_checkpoints": "territory",
        "identity_faults": "fault_type",
        "agent_capabilities": "name",
        "identity_milestones": "title",
        "identity_deliveries": "title",
    }
    display_col = display_map.get(table, "id")

    cur.execute(f"""
        SELECT id, {display_col} AS display,
               1 - (embedding <=> %s::vector)::float AS similarity
        FROM agent_identity.{table}
        WHERE embedding IS NOT NULL
        ORDER BY embedding <=> %s::vector
        LIMIT %s
    """, (emb, emb, limit))
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


# ---------------------------------------------------------------------------
# Merges
# ---------------------------------------------------------------------------
MAX_MERGES = 5  # After this many merges, auto-close and start a new checkpoint

def merge_checkpoint(cp_data):
    """Insert or merge into an existing pending checkpoint of the same territory.
    
    Instead of close+create, this UPDATES the existing checkpoint with new
    discoveries, extending the narrative like RecMem's LLM_merge().
    
    Returns the checkpoint ID (existing or newly created).
    
    Merge budget: after MAX_MERGES (5) merges in the same checkpoint,
    auto-close it and create a new one to prevent unbounded growth.
    """
    territory = cp_data.get("territory")
    if not territory:
        # No territory to match — just insert
        return insert_checkpoint(cp_data)

    conn = connect()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

    # Find existing pending checkpoint in the same territory
    cur.execute("""
        SELECT id, discovery, consolidated_insights, next_step, tags
        FROM agent_identity.session_checkpoints
        WHERE status = 'pendente'
          AND deleted_at IS NULL
          AND territory = %s
        ORDER BY occurred_at DESC
        LIMIT 1
    """, (territory,))
    existing = cur.fetchone()
    cur.close()
    conn.close()

    if not existing:
        # No existing checkpoint — insert new one
        return insert_checkpoint(cp_data)

    # Count existing merges by counting ' | ' separators in discovery
    old_disc = existing["discovery"] or ""
    merge_count = old_disc.count(" | ") + 1  # +1 for this merge

    if merge_count >= MAX_MERGES:
        # Merge budget exhausted: close existing, create new
        close_checkpoint(existing["id"],
                         consolidated_insights=f"Merge budget reached ({MAX_MERGES}). "
                         f"Continued in new checkpoint: {cp_data.get('next_step', 'continued')}")
        return insert_checkpoint(cp_data)

    # Merge: combine discoveries, extend insights, update next_step
    new_disc = cp_data.get("discovery") or ""
    merged_discovery = f"{old_disc} | {new_disc}" if old_disc and new_disc else (old_disc or new_disc)

    old_insights = existing["consolidated_insights"] or ""
    new_insights = cp_data.get("consolidated_insights") or ""
    merged_insights = f"{old_insights} | {new_insights}" if old_insights and new_insights else (old_insights or new_insights)

    # Preserve existing tags, merge new ones
    existing_tags = list(existing["tags"]) if existing.get("tags") else []
    new_tags = cp_data.get("tags", [])
    if isinstance(new_tags, list) and new_tags:
        merged_tags = list(set(existing_tags + new_tags))
    else:
        merged_tags = existing_tags

    # Update existing checkpoint (merge, not replace)
    updates = {
        "discovery": merged_discovery,
        "consolidated_insights": merged_insights,
        "next_step": cp_data.get("next_step"),
        "tags": merged_tags,
    }
    # Carry forward model/provider if not set
    if cp_data.get("model"):
        updates["model"] = cp_data["model"]
    if cp_data.get("provider"):
        updates["provider"] = cp_data["provider"]

    update_checkpoint(existing["id"], updates)
    return existing["id"]
# ---------------------------------------------------------------------------
def get_active_identity_refs():
    """
    Retorna os UUIDs de faults ativos, capabilities ativas e milestones recentes
    para inclusao em capability_refs, fault_refs e milestone_refs de um checkpoint.

    Uso:
        refs = get_active_identity_refs()
        cp_data = {
            ...
            "fault_refs": refs["fault_refs"],
            "capability_refs": refs["capability_refs"],
            "milestone_refs": refs["milestone_refs"],
        }
    """
    conn = connect()
    cur = conn.cursor()

    # faults ativos (severity >= 4, com embedding = tem conteudo semantico)
    cur.execute("""
        SELECT id FROM agent_identity.identity_faults
        WHERE severity >= 4
        ORDER BY created_at DESC
    """)
    fault_refs = [str(r[0]) for r in cur.fetchall()]

    # capabilities ativas
    cur.execute("""
        SELECT id FROM agent_identity.agent_capabilities
        WHERE status = 'active'
        ORDER BY created_at DESC
    """)
    capability_refs = [str(r[0]) for r in cur.fetchall()]

    # milestones recentes (ultimos 30 dias)
    cur.execute("""
        SELECT id FROM agent_identity.identity_milestones
        WHERE created_at > NOW() - INTERVAL '30 days'
        ORDER BY created_at DESC
    """)
    milestone_refs = [str(r[0]) for r in cur.fetchall()]

    cur.close()
    conn.close()

    return {
        "fault_refs": fault_refs,
        "capability_refs": capability_refs,
        "milestone_refs": milestone_refs,
    }


# ---------------------------------------------------------------------------
# Supervisor tracking functions
# ---------------------------------------------------------------------------
def record_failed_attempt(checkpoint_id, action, reason, timestamp=None):
    """
    Append a failed attempt to checkpoint's failed_attempts JSONB array.
    Returns dict with checkpoint_id and the recorded entry.
    """
    cp_id = _resolve_uuid(checkpoint_id, "session_checkpoints")
    conn = connect()
    cur = conn.cursor()
    from datetime import datetime as _dt
    attempt = {
        "action": action,
        "reason": reason,
        "timestamp": timestamp or _dt.now().strftime('%Y-%m-%dT%H:%M:%SZ')
    }
    cur.execute("""
        UPDATE agent_identity.session_checkpoints
        SET failed_attempts = COALESCE(failed_attempts, '[]'::jsonb) || %s::jsonb,
            updated_at = now()
        WHERE id = %s
    """, (json.dumps([attempt]), cp_id))
    if cur.rowcount == 0:
        conn.rollback(); cur.close(); conn.close()
        raise ValueError(f"Checkpoint {cp_id} não encontrado")
    conn.commit(); cur.close(); conn.close()
    return {"checkpoint_id": cp_id, "recorded": attempt}


def record_abandoned_hypothesis(checkpoint_id, hypothesis, why_discarded, timestamp=None):
    """
    Append an abandoned hypothesis to checkpoint's abandoned_reasoning JSONB array.
    Returns dict with checkpoint_id and the recorded entry.
    """
    cp_id = _resolve_uuid(checkpoint_id, "session_checkpoints")
    conn = connect()
    cur = conn.cursor()
    from datetime import datetime as _dt
    entry = {
        "hypothesis": hypothesis,
        "why_discarded": why_discarded,
        "timestamp": timestamp or _dt.now().strftime('%Y-%m-%dT%H:%M:%SZ')
    }
    cur.execute("""
        UPDATE agent_identity.session_checkpoints
        SET abandoned_reasoning = COALESCE(abandoned_reasoning, '[]'::jsonb) || %s::jsonb,
            updated_at = now()
        WHERE id = %s
    """, (json.dumps([entry]), cp_id))
    if cur.rowcount == 0:
        conn.rollback(); cur.close(); conn.close()
        raise ValueError(f"Checkpoint {cp_id} não encontrado")
    conn.commit(); cur.close(); conn.close()
    return {"checkpoint_id": cp_id, "recorded": entry}


def set_next_step_command(checkpoint_id, command):
    """
    Set the exact command/tool call for the next step on a checkpoint.
    'command' deve ser o tool call ou shell command exato, copiável.
    """
    cp_id = _resolve_uuid(checkpoint_id, "session_checkpoints")
    conn = connect()
    cur = conn.cursor()
    cur.execute("""
        UPDATE agent_identity.session_checkpoints
        SET next_step_command = %s, updated_at = now()
        WHERE id = %s
    """, (command, cp_id))
    if cur.rowcount == 0:
        conn.rollback(); cur.close(); conn.close()
        raise ValueError(f"Checkpoint {cp_id} não encontrado")
    conn.commit(); cur.close(); conn.close()
    return {"checkpoint_id": cp_id, "next_step_command": command}


def get_failed_attempts(ident, by_territory=False):
    """
    Get failed_attempts, abandoned_reasoning, and next_step_command from a
    checkpoint. Se by_territory=True, ident é tratado como territory name e
    busca o checkpoint pendente mais recente naquele território.
    Retorna dict completo com os 3 campos + next_step.
    """
    conn = connect()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    if by_territory:
        cur.execute("""
            SELECT id, territory, failed_attempts, abandoned_reasoning,
                   next_step_command, next_step
            FROM agent_identity.session_checkpoints
            WHERE territory = %s AND status = 'pendente' AND deleted_at IS NULL
            ORDER BY occurred_at DESC LIMIT 1
        """, (ident,))
    else:
        cp_id = _resolve_uuid(ident, "session_checkpoints")
        cur.execute("""
            SELECT id, territory, failed_attempts, abandoned_reasoning,
                   next_step_command, next_step
            FROM agent_identity.session_checkpoints WHERE id = %s
        """, (cp_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row:
        raise ValueError(f"Checkpoint não encontrado: {ident}")
    return {
        "checkpoint_id": str(row["id"]),
        "territory": row["territory"],
        "failed_attempts": row["failed_attempts"] or [],
        "abandoned_reasoning": row["abandoned_reasoning"] or [],
        "next_step_command": row["next_step_command"],
        "next_step": row["next_step"],
    }


# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Deletes
# ---------------------------------------------------------------------------
def delete_tech_kb(entry_id):
    """Delete a tech_kb entry by ID. Supports UUID prefix (8+ chars)."""
    if not entry_id:
        raise ValueError("entry_id é obrigatório para delete_tech_kb")
    entry_id = _resolve_uuid(entry_id, "tech_knowledge_base")
    conn = connect()
    cur = conn.cursor()
    cur.execute("DELETE FROM agent_identity.tech_knowledge_base WHERE id = %s", (entry_id,))
    if cur.rowcount == 0:
        conn.rollback()
        cur.close()
        conn.close()
        raise ValueError(f"Entry {entry_id} não encontrada")
    conn.commit()
    cur.close()
    conn.close()
    return True


def delete_fault(fault_id):
    """Delete an identity fault by ID. Supports UUID prefix (8+ chars)."""
    if not fault_id:
        raise ValueError("fault_id é obrigatório para delete_fault")
    fault_id = _resolve_uuid(fault_id, "identity_faults")
    conn = connect()
    cur = conn.cursor()
    cur.execute("DELETE FROM agent_identity.identity_faults WHERE id = %s", (fault_id,))
    if cur.rowcount == 0:
        conn.rollback()
        cur.close()
        conn.close()
        raise ValueError(f"Fault {fault_id} não encontrado")
    conn.commit()
    cur.close()
    conn.close()
    return True


def delete_checkpoint(cp_id):
    """Delete a session checkpoint by ID (hard delete). Supports UUID prefix (8+ chars)."""
    if not cp_id:
        raise ValueError("cp_id é obrigatório para delete_checkpoint")
    cp_id = _resolve_uuid(cp_id, "session_checkpoints")
    conn = connect()
    cur = conn.cursor()
    cur.execute("DELETE FROM agent_identity.session_checkpoints WHERE id = %s", (cp_id,))
    if cur.rowcount == 0:
        conn.rollback()
        cur.close()
        conn.close()
        raise ValueError(f"Checkpoint {cp_id} não encontrado")
    conn.commit()
    cur.close()
    conn.close()
    return True


# ---------------------------------------------------------------------------
# Milestones
# ---------------------------------------------------------------------------
def insert_milestone(milestone_data):
    """Insert a new identity milestone. Uses gen_random_uuid() if no id."""
    conn = connect()
    cur = conn.cursor()

    emb_text = " | ".join(str(milestone_data.get(k, "")) for k in ["title", "description"] if milestone_data.get(k))
    emb = make_embedding(emb_text) if emb_text else None
    ms_id = milestone_data.get("id")

    if ms_id:
        cur.execute("""
            INSERT INTO agent_identity.identity_milestones
                (id, milestone_type, title, description, session_id,
                 capability_refs, fault_refs, significance,
                 embedding)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::vector)
        """, (
            ms_id,
            milestone_data.get("milestone_type"),
            milestone_data.get("title"),
            milestone_data.get("description"),
            milestone_data.get("session_id"),
            milestone_data.get("capability_refs", []),
            milestone_data.get("fault_refs", []),
            milestone_data.get("significance"),
            emb,
        ))
    else:
        cur.execute("""
            INSERT INTO agent_identity.identity_milestones
                (milestone_type, title, description, session_id,
                 capability_refs, fault_refs, significance,
                 embedding)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s::vector)
            RETURNING id
        """, (
            milestone_data.get("milestone_type"),
            milestone_data.get("title"),
            milestone_data.get("description"),
            milestone_data.get("session_id"),
            milestone_data.get("capability_refs", []),
            milestone_data.get("fault_refs", []),
            milestone_data.get("significance"),
            emb,
        ))
        ms_id = cur.fetchone()[0]
    conn.commit()
    cur.close()
    conn.close()
    return ms_id


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] in ("--help", "-h"):
        print("Usage: identity_db.py <command> [args...]")
        print()
        print("Tag commands:")
        print("  tag-checkpoint <id> <t1,t2>    Add tags to a checkpoint (merge)")
        print()
        print("Read commands:")
        print("  faults                       List faults severity >= 4")
        print("  capabilities                 List active capabilities")
        print("  milestones                   List recent milestones")
        print("  checkpoints                  List pending checkpoints")
        print("  search <table> <query>       Semantic search across table")
        print("  hybrid-search <table> <query>  Hybrid FTS+vector search (Fase 4)")
        print("  tech_kb [--semantic] [q]     Search tech_knowledge_base")
        print("  tech_kb_get <id>             Get single tech_kb entry")
        print("  refs                         List active identity refs (faults, caps, milestones)")
        print()
        print("Mutation commands (avoids SQL/Python sandbox):")
        print("  insert-checkpoint <json>     Insert checkpoint (auto-fills session_id from env)")
        print("  merge-checkpoint <json>      Insert or merge into pending checkpoint of same territory")
        print("  update-checkpoint <id> <k=v> Update checkpoint fields (k=v,k=v,...)")
        print("  close-checkpoint <id> [ins]  Mark checkpoint as concluded")
        print("  insert-milestone <json>      Insert identity milestone")
        print("  insert-tech-kb <json>        Insert tech_kb entry")
        print("  insert-fault <json>          Insert identity fault")
        print("  update-tech-kb <id> <k=v>    Update tech_kb fields (k=v,k=v,...)")
        print("  update-fault <id> <k=v>      Update fault fields (k=v,k=v,...)")
        print("  delete-checkpoint <id>       Hard delete checkpoint")
        print("  delete-tech-kb <id>          Hard delete tech_kb entry")
        print("  delete-fault <id>            Hard delete fault")
        print("  enrich [--dry-run]           Run enrichment script")
        print("  record-failed-attempt <id> <action> <reason>  Append failed attempt")
        print("  record-abandoned-hypothesis <id> <h> <why>    Append abandoned hypothesis")
        print("  set-next-step-command <id> <cmd>              Set exact next step command")
        print("  get-failed-attempts <id>                     Get failures+hypotheses by UUID")
        print("  get-failed-attempts --territory <name>        Get failures+hypotheses by territory")
        sys.exit(1)

    cmd = sys.argv[1]

    # ---- READ COMMANDS ----

    if cmd == "faults":
        rows = query_faults()
        for r in rows:
            print(f"[{r['severity']}] {r['fault_type']}: {r['symptom'][:80] if r['symptom'] else 'N/A'}")
            print(f"     → {r['countermeasure'][:100] if r['countermeasure'] else 'N/A'}")

    elif cmd == "capabilities":
        rows = query_capabilities()
        for r in rows:
            print(f"[{r['capability_type']}] {r['name']}: {r['description'][:80] if r['description'] else 'N/A'}")

    elif cmd == "milestones":
        rows = query_milestones()
        for r in rows:
            print(f"[{r['milestone_type']}] {r['title']}")

    elif cmd == "checkpoints":
        rows = query_checkpoints()
        for r in rows:
            print(f"[{r['status']}] {r['territory'][:80] if r['territory'] else 'N/A'}")
            print(f"     next: {r['next_step'][:80] if r['next_step'] else 'N/A'}")

    elif cmd == "search" and len(sys.argv) >= 4:
        raw_table = sys.argv[2]
        query_text = sys.argv[3]
        table_map = {
            "checkpoints": "session_checkpoints",
            "faults": "identity_faults",
            "capabilities": "agent_capabilities",
            "milestones": "identity_milestones",
            "deliveries": "identity_deliveries",
            "tech_kb": "tech_knowledge_base",
            "tech-knowledge": "tech_knowledge_base",
            "tech_knowledge_base": "tech_knowledge_base",
        }
        table = table_map.get(raw_table, raw_table)
        rows = semantic_search(table, query_text)
        if "--json" in sys.argv or "-j" in sys.argv:
            import json as _json
            output = []
            for r in rows:
                output.append({"id": r["id"], "display": r["display"], "similarity": round(r["similarity"], 3)})
            print(_json.dumps(output, ensure_ascii=False))
        else:
            for r in rows:
                print(f"  {r['id']} {r['display']}: sim={r['similarity']:.3f}")

    elif cmd == "hybrid-search" and len(sys.argv) >= 4:
        raw_table = sys.argv[2]
        query_text = sys.argv[3]
        table_map = {
            "checkpoints": "session_checkpoints",
            "faults": "identity_faults",
            "capabilities": "agent_capabilities",
            "milestones": "identity_milestones",
            "deliveries": "identity_deliveries",
            "tech_kb": "tech_knowledge_base",
            "tech-knowledge": "tech_knowledge_base",
            "tech_knowledge_base": "tech_knowledge_base",
        }
        table = table_map.get(raw_table, raw_table)
        rows = hybrid_search(table, query_text)
        if "--json" in sys.argv or "-j" in sys.argv:
            import json as _json
            output = []
            for r in rows:
                output.append({
                    "id": r["id"], "display": r["display"],
                    "fts_score": round(r["fts_score"], 4),
                    "vector_score": round(r["vector_score"], 4),
                    "similarity": round(r["similarity"], 4),
                })
            print(_json.dumps(output, ensure_ascii=False))
        else:
            for r in rows:
                print(f"  {r['id']} {r['display']}: score={r['similarity']:.4f} (fts={r['fts_score']:.4f} vec={r['vector_score']:.4f})")

    elif cmd == "tech_kb":
        if len(sys.argv) >= 3:
            arg = sys.argv[2]
            # If arg looks like a UUID -> route to get_tech_kb (single entry by ID)
            if re.match(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$', arg, re.I):
                entry = get_tech_kb(arg)
                if entry:
                    _print_tech_kb_full(entry)
                else:
                    print("Entry not found")
                sys.exit(0)
            use_semantic = "--semantic" in sys.argv or "-s" in sys.argv
            args = [a for a in sys.argv[2:] if not a.startswith('-')]
            query_text = args[0] if args else None
            rows = query_tech_kb(query=query_text, semantic=use_semantic)
        else:
            rows = query_tech_kb(limit=20)
        for r in rows:
            sim = r.get('similarity', None)
            sim_str = f" sim={sim:.2f}" if sim else ""
            print(f"  [{r['category']:12s}]{sim_str} {r['name'][:70]}")
            print(f"     {r['id']} | tags: {r.get('tags','')[:60]}")

    elif cmd == "tech_kb_get" and len(sys.argv) >= 3:
        entry = get_tech_kb(sys.argv[2])
        if entry:
            _print_tech_kb_full(entry)
        else:
            print("Entry not found")

    elif cmd == "refs":
        refs = get_active_identity_refs()
        print(f"fault_refs: {len(refs['fault_refs'])} UUIDs (severity >= 4)")
        for r in refs['fault_refs'][:5]:
            print(f"  {r}")
        if len(refs['fault_refs']) > 5:
            print(f"  ... and {len(refs['fault_refs'])-5} more")
        print(f"\ncapability_refs: {len(refs['capability_refs'])} UUIDs (active)")
        for r in refs['capability_refs'][:5]:
            print(f"  {r}")
        if len(refs['capability_refs']) > 5:
            print(f"  ... and {len(refs['capability_refs'])-5} more")
        print(f"\nmilestone_refs: {len(refs['milestone_refs'])} UUIDs (last 30 days)")
        for r in refs['milestone_refs'][:5]:
            print(f"  {r}")
        if len(refs['milestone_refs']) > 5:
            print(f"  ... and {len(refs['milestone_refs'])-5} more")

    # ---- MUTATION COMMANDS ----

    elif cmd == "insert-checkpoint":
        if len(sys.argv) >= 3:
            cp_data = json.loads(sys.argv[2])
        else:
            cp_data = _read_input()
        cp_id = insert_checkpoint(cp_data)
        print(f"Inserted: {cp_id}")

    elif cmd == "merge-checkpoint":
        if len(sys.argv) >= 3:
            cp_data = json.loads(sys.argv[2])
        else:
            cp_data = _read_input()
        cp_id = merge_checkpoint(cp_data)
        print(f"Merged: {cp_id}")

    elif cmd == "update-checkpoint" and len(sys.argv) >= 4:
        cp_id = sys.argv[2]
        updates = {}
        for pair in sys.argv[3].split(","):
            if "=" in pair:
                k, v = pair.split("=", 1)
                updates[k.strip()] = v.strip()
        result = update_checkpoint(cp_id, updates)
        print(f"Updated: {result}")

    elif cmd == "close-checkpoint" and len(sys.argv) >= 3:
        cp_id = sys.argv[2]
        insights = sys.argv[3] if len(sys.argv) >= 4 else None
        close_checkpoint(cp_id, insights)
        print(f"Closed: {cp_id}")

    elif cmd == "tag-checkpoint" and len(sys.argv) >= 4:
        cp_id = sys.argv[2]
        raw_tags = sys.argv[3]
        # Accept comma-separated list, format as PostgreSQL array literal
        tags_list = [t.strip() for t in raw_tags.split(",") if t.strip()]
        # Merge with existing tags instead of replacing
        import json as _j
        # Get current checkpoint to merge tags
        # Get existing tags via direct SQL (SELECT only, not mutation)
        _conn = connect()
        _cur = _conn.cursor()
        _cur.execute("SELECT tags FROM agent_identity.session_checkpoints WHERE id = %s", (cp_id,))
        _row = _cur.fetchone()
        _existing_tags = list(_row[0]) if _row and _row[0] else []
        _cur.close()
        _conn.close()
        _merged = list(set(_existing_tags + tags_list))
        # For TEXT[] column, psycopg2 adapts Python list natively
        update_checkpoint(cp_id, {"tags": _merged})
        print(f"Tagged checkpoint {cp_id} — added: {tags_list}, total: {_merged}")

    elif cmd == "insert-milestone":
        if len(sys.argv) >= 3:
            ms_data = json.loads(sys.argv[2])
        else:
            ms_data = _read_input()
        ms_id = insert_milestone(ms_data)
        print(f"Milestone inserted: {ms_id}")

    elif cmd == "insert-tech-kb":
        if len(sys.argv) >= 3:
            kb_data = json.loads(sys.argv[2])
        else:
            kb_data = _read_input()
        kb_id = insert_tech_kb(kb_data)
        print(f"TechKB inserted: {kb_id}")

    elif cmd == "insert-fault":
        if len(sys.argv) >= 3:
            fault_data = json.loads(sys.argv[2])
        else:
            fault_data = _read_input()
        fault_id = insert_fault(fault_data)
        print(f"Fault inserted: {fault_id}")

    elif cmd == "update-tech-kb" and len(sys.argv) >= 4:
        kb_id = sys.argv[2]
        updates = {}
        for pair in sys.argv[3].split(","):
            if "=" in pair:
                k, v = pair.split("=", 1)
                updates[k.strip()] = v.strip()
        result = update_tech_kb(kb_id, updates)
        print(f"Updated tech_kb: {result}")

    elif cmd == "update-fault" and len(sys.argv) >= 4:
        fault_id = sys.argv[2]
        updates = {}
        for pair in sys.argv[3].split(","):
            if "=" in pair:
                k, v = pair.split("=", 1)
                updates[k.strip()] = v.strip()
        result = update_fault(fault_id, updates)
        print(f"Updated fault: {result}")

    elif cmd == "delete-checkpoint" and len(sys.argv) >= 3:
        delete_checkpoint(sys.argv[2])
        print(f"Deleted checkpoint: {sys.argv[2]}")

    elif cmd == "delete-tech-kb" and len(sys.argv) >= 3:
        delete_tech_kb(sys.argv[2])
        print(f"Deleted tech_kb: {sys.argv[2]}")

    elif cmd == "delete-fault" and len(sys.argv) >= 3:
        delete_fault(sys.argv[2])
        print(f"Deleted fault: {sys.argv[2]}")

    elif cmd == "record-failed-attempt" and len(sys.argv) >= 5:
        result = record_failed_attempt(sys.argv[2], sys.argv[3], sys.argv[4])
        import json as _j; print(_j.dumps(result, ensure_ascii=False))

    elif cmd == "record-abandoned-hypothesis" and len(sys.argv) >= 5:
        result = record_abandoned_hypothesis(sys.argv[2], sys.argv[3], sys.argv[4])
        import json as _j; print(_j.dumps(result, ensure_ascii=False))

    elif cmd == "set-next-step-command" and len(sys.argv) >= 4:
        result = set_next_step_command(sys.argv[2], sys.argv[3])
        import json as _j; print(_j.dumps(result, ensure_ascii=False))

    elif cmd == "get-failed-attempts" and len(sys.argv) >= 3:
        by_territory = "--territory" in sys.argv
        if by_territory:
            idx = sys.argv.index("--territory")
            target = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else sys.argv[2]
        else:
            target = sys.argv[2]
        result = get_failed_attempts(target, by_territory=by_territory)
        import json as _j; print(_j.dumps(result, ensure_ascii=False, indent=2))

    elif cmd == "enrich":
        import subprocess
        args = [sys.executable, os.path.expanduser("~/.hermes/scripts/enrich_checkpoint_tokens.py")]
        if "--dry-run" in sys.argv:
            args.append("--dry-run")
        result = subprocess.run(args, capture_output=True, text=True)
        print(result.stdout)
        if result.stderr:
            print(result.stderr, file=sys.stderr)

    else:
        print("Unknown command: " + cmd)
        print("Run with no arguments to see available commands.")
        sys.exit(1)