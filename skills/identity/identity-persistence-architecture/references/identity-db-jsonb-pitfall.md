# JSONB Pitfall in identity_db.py — tech_knowledge_base.content

## The Problem

The `content` column in `agent_identity.tech_knowledge_base` is **JSONB**, not TEXT.
PostgreSQL expects a valid JSON string when inserting into a JSONB column.

## Symptom

```
psycopg2.errors.InvalidTextRepresentation: invalid input syntax for type json
DETAIL:  Token "Ollama" is invalid.
CONTEXT:  JSON data, line 1: Ollama...
```

## Root Cause

Both `insert_tech_kb()` and `update_tech_kb()` in `identity_db.py` had the same bug:
they only called `json.dumps(content)` when content was a `dict`, passing raw strings
directly to psycopg2. psycopg2 then tried to interpret the string as a JSON literal
and failed.

## Fixes Applied 09/06/2026

### insert_tech_kb (line 673)

**Before:**
```python
json.dumps(content) if isinstance(content, dict) else content,  # ❌
```

**After:**
```python
json.dumps(content),  # ✅ always serializes
```

### update_tech_kb (line 728)

**Before:**
```python
if "content" in valid_updates and isinstance(valid_updates["content"], dict):
    valid_updates["content"] = json.dumps(valid_updates["content"])  # ❌
```

**After:**
```python
if "content" in valid_updates:
    valid_updates["content"] = json.dumps(valid_updates["content"])  # ✅
```

## Why This Error Keeps Happening

The agent's natural instinct is to pass content as a plain string — it's text, after
all. But the schema stores it as JSONB. Every time a new developer (or the same agent
in a fresh session) writes an insert/update function for tech_kb, they will make this
mistake unless the pattern is explicitly enforced.

**Rule:** ANY function that writes to a JSONB column MUST call `json.dumps()` on the
value unconditionally. Never check `isinstance()` — always serialize.

## All JSONB Columns in agent_identity

| Table | Column | Insert fn | Update fn | Status |
|-------|--------|-----------|-----------|--------|
| tech_knowledge_base | content | ✅ json.dumps() | ✅ json.dumps() | Fixed 09/06 |
| tech_knowledge_base | tags | ✅ json.dumps() | ⚠️ Must pass pre-serialized | Known issue |
| session_checkpoints | token_usage | ✅ json.dumps() | N/A | OK |
| session_checkpoints | tags | ✅ json.dumps() | ✅ json.dumps() | OK |

## How to Use identity_db.py insert-tech-kb

### Via CLI (shell)

```bash
source ~/.hermes/hermes-agent/venv/bin/activate
python3 ~/.hermes/scripts/identity_db.py insert-tech-kb '{
  "name": "Title",
  "category": "pitfall",
  "content": "Plain text content here...",
  "tags": ["tag1", "tag2"],
  "source": "url"
}'
```

The CLI parses the JSON argument, then calls `insert_tech_kb()` which
internally does `json.dumps(content)`.

### Via Python import

```python
import sys
sys.path.insert(0, '~/.hermes/scripts')
from identity_db import insert_tech_kb

data = {
    "name": "Title",
    "category": "pitfall",
    "content": "Plain text content...",  # string, not dict
    "tags": ["tag1", "tag2"],
    "source": "url"
}
kb_id = insert_tech_kb(data)  # ✅ json.dumps() is internal
```

## Prevention Pattern

When adding a new function that writes to a JSONB column in PostgreSQL via psycopg2:

```python
# ❌ WRONG — fails for string values
cur.execute("INSERT INTO t (jsonb_col) VALUES (%s)", (raw_string,))

# ❌ WRONG — conditional serialization misses string case
cur.execute("INSERT INTO t (jsonb_col) VALUES (%s)", (
    json.dumps(val) if isinstance(val, dict) else val,
))

# ✅ CORRECT — always serialize
cur.execute("INSERT INTO t (jsonb_col) VALUES (%s)", (json.dumps(val),))
```

The pattern is: **`json.dumps(val)` unconditionally**. No isinstance check.
No conditional. Always.
