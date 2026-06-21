#!/usr/bin/env python3
"""
migration-supabase-to-pgvector.py — Reference: one-shot migration script.

Migrate agent identity layer from Supabase Cloud to local pgvector (Docker).
Reads via Supabase REST API → generates embeddings via Ollama → inserts into
local pgvector (agent_identity schema). Idempotent (ON CONFLICT DO NOTHING).

Usage:
  source ~/.hermes/hermes-agent/venv/bin/activate
  python3 migration-supabase-to-pgvector.py

Requires: psycopg2-binary, requests (both in Hermes venv)
Environment: secrets.env (for SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)
Target: localhost:5433, db=openbrain, user=postgres, password=***PG_PASSWORD***
"""
import json, os, re, sys, time
import requests
import psycopg2

# --- Credentials (read from file, NOT shell source — avoids redact_secrets) ---
SECRETS_PATH = os.path.expanduser("~/.hermes/secrets.env")
secrets = {}
if os.path.exists(SECRETS_PATH):
    with open(SECRETS_PATH) as f:
        for line in f:
            m = re.match(r'^(\w+)=["\']?(.+?)["\']?\s*(?:#.*)?$', line)
            if m:
                secrets[m.group(1)] = m.group(2).strip('"').strip("'")

SUPABASE_URL = secrets.get("SUPABASE_URL", "")
SUPABASE_KEY = secrets.get("SUPABASE_SERVICE_ROLE_KEY", "")

# --- Local config ---
LOCAL = dict(host="localhost", port=5433, dbname="openbrain",
             user="postgres", password="***PG_PASSWORD***")
OLLAMA_URL = "http://localhost:11434/api/embed"
EMBED_MODEL = "nomic-embed-text"  # 768d

# Type hints for psycopg2 adaptation
TEXT_ARRAY = {"domain_scope","target_capabilities","legacy_refs","tags",
              "capability_refs","fault_refs","milestone_refs","blocks","tech_kb_refs"}
JSONB_COLS = {"refs", "decisions"}

def fetch(table, params=""):
    url = f"{SUPABASE_URL}/rest/v1/{table}?{params}" if params else f"{SUPABASE_URL}/rest/v1/{table}"
    r = requests.get(url, headers={"apikey": SUPABASE_KEY,
                     "Authorization": f"Bearer {SUPABASE_KEY}"})
    r.raise_for_status()
    return r.json()

def embed(text):
    if not text or text.strip() == "":
        return None
    r = requests.post(OLLAMA_URL, json={"model": EMBED_MODEL, "input": str(text)[:8000]}, timeout=30)
    r.raise_for_status()
    return r.json()["embeddings"][0]

def prepare(val, col):
    if val is None or (isinstance(val, str) and val.lower() == "none"):
        return None
    if isinstance(val, (int, float, bool)):
        return val
    if col in JSONB_COLS:
        return json.dumps(val)
    if col in TEXT_ARRAY and isinstance(val, list):
        return val  # psycopg2 adapts Python list → TEXT[]
    if isinstance(val, (dict, list)):
        return json.dumps(val)
    return str(val)

def text_for_embed(row, cols):
    return " | ".join(
        " ".join(str(x) for x in row[c]) if isinstance(row.get(c), list)
        else str(row[c]) for c in cols if row.get(c))

def connect():
    return psycopg2.connect(**LOCAL)

TABLES = [
    {"name":"session_checkpoints","order":"occurred_at.desc",
     "text_cols":["territory","vector_intent","discovery","consolidated_insights","next_step"],
     "cols":["id","session_id","session_title","model","provider","created_at","updated_at",
             "territory","domain_scope","operating_mode","vector_intent","target_capabilities",
             "discovery","pattern_recognized","consolidated_insights","legacy_refs","occurred_at",
             "status","project","client","next_step","blocker","tags","capability_refs",
             "fault_refs","milestone_refs","decisions","value_amount","value_currency",
             "deleted_at","working_dir","repo_path"]},
    {"name":"identity_faults","order":"severity.desc",
     "text_cols":["fault_type","symptom","root_cause","countermeasure"],
     "cols":["id","fault_type","symptom","root_cause","blocks","evidence_session",
             "evidence_quote","refs","countermeasure","severity","created_at"]},
    {"name":"agent_capabilities","order":"created_at.desc",
     "text_cols":["name","description","capability_type","origin"],
     "cols":["id","name","capability_type","description","origin","fault_refs",
             "tech_kb_refs","status","created_at","updated_at"]},
    {"name":"identity_milestones","order":"created_at.desc",
     "text_cols":["title","description","milestone_type","significance"],
     "cols":["id","milestone_type","title","description","session_id",
             "capability_refs","fault_refs","significance","created_at"]},
    {"name":"identity_deliveries","order":"created_at.desc",
     "text_cols":["title","description","delivery_type"],
     "cols":["id","delivery_type","title","description","session_id",
             "capability_refs","fault_refs","status","created_at"]},
    {"name":"capability_dependencies","order":"","text_cols":[],
     "cols":["id","capability_id","depends_on_id","relationship","notes"]},
]

total=0
for meta in TABLES:
    print(f"\n--- {meta['name']} ---")
    rows = fetch(meta['name'], f"order={meta['order']}" if meta['order'] else "")
    if not rows: continue
    conn, cur = connect(), conn.cursor()
    ph = ", ".join(f"%({c})s" for c in meta['cols'])
    sql = f"""INSERT INTO agent_identity.{meta['name']} ({', '.join(meta['cols'])}, embedding)
              VALUES ({ph}, %(embedding)s::vector)
              ON CONFLICT {'(capability_id,depends_on_id)' if meta['name']=='capability_dependencies' else '(id)'} DO NOTHING"""
    for i, row in enumerate(rows):
        p = {c: prepare(row.get(c), c) for c in meta['cols']}
        p["embedding"] = embed(text_for_embed(row, meta["text_cols"])) if meta["text_cols"] else None
        try:
            cur.execute(sql, p); conn.commit(); total += 1
        except Exception as e:
            conn.rollback(); print(f"  [ERR] row {i}: {str(e)[:120]}")
    cur.close(); conn.close()
    print(f"  {len(rows)} processed")

print(f"\nTotal: {total} rows migrated")