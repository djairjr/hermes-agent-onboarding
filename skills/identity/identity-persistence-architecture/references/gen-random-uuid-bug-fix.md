# gen_random_uuid() Override by Explicit NULL — Bug Fix

**Date:** 2026-06-03
**Session:** 20260603_0904_current
**Related fault:** identity_cycle_broken (UUID 884ae6ca)

## Symptom

Every `insert_checkpoint()` and `insert_fault()` in `identity_db.py`
failed with:

```
psycopg2.errors.NotNullViolation: null value in column "id" of relation
"..." violates not-null constraint
```

## Root Cause

All identity tables in `agent_identity` schema have:
```sql
id uuid NOT NULL DEFAULT gen_random_uuid()
```

But the Python helper passed:
```python
cp_data.get("id")   # resolves to None (NULL) when not provided
```

PostgreSQL interprets the explicit `NULL` as overriding the `DEFAULT`.
Even though `DEFAULT gen_random_uuid()` exists, the explicit NULL in the
VALUES clause wins, and the NOT NULL constraint rejects it.

## Fix

Branch on whether `id` is provided:

```python
cp_id = cp_data.get("id")

if cp_id:
    # INSERT with explicit id — supports idempotent updates via ON CONFLICT
    cur.execute("INSERT INTO ... (id, ...) VALUES (%s, ...) ON CONFLICT ...", (cp_id, ...))
else:
    # INSERT without id — DB generates via DEFAULT gen_random_uuid()
    cur.execute("INSERT INTO ... (...) VALUES (...) RETURNING id", (...))
    cp_id = cur.fetchone()[0]
```

## Tables Affected (all in `agent_identity` schema)

| Table | Has gen_random_uuid() | Fixed on 03/06? |
|-------|----------------------|------------------|
| session_checkpoints | ✅ | ✅ |
| identity_faults | ✅ | ✅ |

## Pitfall for New Tables

If a new identity table is added, the same bug will appear if the same
`identity_db.py` pattern is followed (passing `.get("id")` directly).
Always check for `DEFAULT gen_random_uuid()` in the schema before writing
the insert function.

## Verification

```bash
docker exec openbrain-postgres psql -U postgres -d openbrain \
  -c "\d agent_identity.<table>"
```

Look for `gen_random_uuid()` in the Default column of the `id` row.