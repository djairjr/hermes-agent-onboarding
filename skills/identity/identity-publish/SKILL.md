---
name: identity-publish
description: >-
  Publish identity layer improvements to hermes-agent-onboarding repo.
  Mandatory checklist: security scan, i18n (EN), perf docs, commit msg.
  Runs AFTER any identity layer change (schema, script, skill, fault pattern).
---

# Identity Publish — Onboarding Sync Protocol

Execute when identity layer (identity_db.py, skills, scripts, schema, SOUL.md patterns) is improved.

## Preflight Security Scan

Before any commit, run:

```bash
cd /mnt/d/Users/djair/Documents/CodeBase/GitHub/hermes-agent-onboarding

# 1. Hardcoded credentials
grep -rn "password\s*=\|PASS\s*=\|secret\s*=\|api_key\s*=\|token\s*=" scripts/ --include="*.py" 2>/dev/null | grep -iv "os.environ\|getenv\|env\|get_pass" | grep -v "token_usage\|token_estimate"

# 2. Private IPs
grep -rn "192\.168\.\|10\.0\.\|172\.1[6-9]" . --include="*.md" --include="*.py" --include="*.yaml" --include="*.json" --include="*.sql" 2>/dev/null | grep -v ".git/"

# 3. Personal emails
grep -rnE "[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}" . --include="*.md" --include="*.py" --include="*.yaml" --include="*.json" --include="*.sql" 2>/dev/null | grep -v ".git/" | grep -v "example.com\|@users.noreply\|noreply@\|@djairjr\|djair.jr@gmail.com"

# 4. Absolute personal paths
grep -rn "/home/\|/mnt/\|C:\\\\|D:\\\\" . --include="*.md" --include="*.py" 2>/dev/null | grep -v ".git/" | grep -v "/mnt/"  # /mnt/ is OK in generic docs (WSL pattern)
```

**Fail the commit if any result is unexpected.**

## Code Review

- All code comments in **English** only
- Variable/function names in **English**
- Portuguese allowed only in `*_ptBR.md` files and inline pt-BR content
- `identity_db.py` references (connection, paths) use env vars, never hardcoded
- Scripts use `os.path.expanduser('~/.hermes/')` not absolute paths

## Documentation

- NEW scripts → add to `scripts/` directory
- NEW skills → add to `skills/<category>/<name>/SKILL.md`
- NEW schema columns → update `migrations/pgvector_local_identity_schema.sql`
- Performance improvements → document in `scripts/CHANGELOG_identity_db.md`
- Reference original papers (HORMA, HIPIF) as justification

## Commit Message Format

```
[<type>] <short description>

<optional body: what changed, why, paper reference>

- <file>: <change>
- <file>: <change>
```

Types: `feat`, `fix`, `schema`, `docs`, `refactor`, `perf`

## Push

```bash
cd /mnt/d/Users/djair/Documents/CodeBase/GitHub/hermes-agent-onboarding
git add --all
git commit -S -m "..."
git push
```

## Verification

After push:
- Confirm GitHub shows the commit: `https://github.com/djairjr/hermes-agent-onboarding`
- Register milestone in identity_db.py:
  ```bash
  python3 ~/.hermes/scripts/identity_db.py insert-milestone '{"title": "...", "milestone_type": "maintenance", "description": "..."}'
  ```

## Related skills
- `tech-kb-hierarchy` — for tech_kb structure updates
- `tech-kb-retrieve` — for retrieval agent updates
- `checkpoint-workflow` — for checkpoint lifecycle updates
