---
name: identity-benchmark
description: >-
  Comparative benchmarking of identity layer performance.
  Tracks faults, tokens, checkpoints, tech_kb growth over time.
  Generates improvement/regression reports.
---

# Identity Benchmark — Performance Comparator

Run this skill periodically (weekly recommended) or before/after major identity layer changes.

## Metrics Tracked

| Metric | Source | What it measures |
|--------|--------|------------------|
| Faults (total) | `identity_db.py faults` | Total active + resolved faults |
| Faults by severity | `identity_db.py faults` | Distribution (sev 3/4/5) |
| Fault recurrence | `identity_db.py search identity_faults` | Same fault type appearing twice |
| Checkpoints/session | `identity_db.py checkpoints` | Avg checkpoints created per session |
| Checkpoint completion | `identity_db.py checkpoints` | Ratio concluded/pending |
| Tech KB growth | `identity_db.py tech_kb` | Entries added per period |
| Provenance coverage | `link_session_provenance.py --show` | % entries with session_ids |
| Token usage | `identity_db.py checkpoints` | Avg input/output tokens per checkpoint |

## Collect Baseline

```bash
# Store current state as baseline
source ~/.hermes/hermes-agent/venv/bin/activate

python3 -c "
import sys, json, subprocess
sys.path.insert(0, '/home/djairguilherme/.hermes/scripts')
from identity_db import connect

conn = connect()
cur = conn.cursor()

# Total faults
cur.execute('SELECT COUNT(*) FROM agent_identity.identity_faults')
total_faults = cur.fetchone()[0]

# Faults by severity
cur.execute('''
    SELECT severity, COUNT(*) FROM agent_identity.identity_faults
    GROUP BY severity ORDER BY severity DESC
''')
faults_by_sev = {str(r[0]): r[1] for r in cur.fetchall()}

# Checkpoints
cur.execute(\"SELECT COUNT(*) FROM agent_identity.session_checkpoints\")
total_cps = cur.fetchone()[0]
cur.execute(\"SELECT COUNT(*) FROM agent_identity.session_checkpoints WHERE status='concluida'\")
concluded_cps = cur.fetchone()[0]
cur.execute(\"SELECT COUNT(*) FROM agent_identity.session_checkpoints WHERE status='pendente'\")
pending_cps = cur.fetchone()[0]

# Tech KB
cur.execute('SELECT COUNT(*) FROM agent_identity.tech_knowledge_base')
total_techkb = cur.fetchone()[0]
cur.execute('''
    SELECT COUNT(*) FROM agent_identity.tech_knowledge_base
    WHERE session_ids IS NOT NULL AND jsonb_array_length(session_ids) > 0
''')
techkb_with_prov = cur.fetchone()[0]

# Insert benchmark snapshot
from identity_db import insert_tech_kb
from datetime import datetime

snapshot = {
    'name': 'BENCHMARK: Identity Layer Snapshot ' + datetime.now().strftime('%Y-%m-%d'),
    'category': 'benchmark',
    'tags': json.dumps(['benchmark', 'identity-snapshot', datetime.now().strftime('%Y-%m-%d')]),
    'source': 'identity-benchmark skill',
    'content': json.dumps({
        'snapshot_date': datetime.now().isoformat(),
        'faults': {
            'total': total_faults,
            'by_severity': faults_by_sev,
        },
        'checkpoints': {
            'total': total_cps,
            'concluded': concluded_cps,
            'pending': pending_cps,
            'completion_rate': round(concluded_cps / total_cps * 100, 1) if total_cps > 0 else 0,
        },
        'tech_kb': {
            'total': total_techkb,
            'with_provenance': techkb_with_prov,
            'provenance_pct': round(techkb_with_prov / total_techkb * 100, 1) if total_techkb > 0 else 0,
        }
    })
}
eid = insert_tech_kb(snapshot)
print(f'Baseline stored: {eid}')
"
```

## Compare with Previous Baseline

```bash
source ~/.hermes/hermes-agent/venv/bin/activate

python3 -c "
import sys, json
sys.path.insert(0, '/home/djairguilherme/.hermes/scripts')
from identity_db import connect, insert_tech_kb

# Get last two benchmark snapshots
conn = connect()
cur = conn.cursor()
cur.execute(\"\"\"
    SELECT id, name, content, created_at
    FROM agent_identity.tech_knowledge_base
    WHERE category = 'benchmark'
      AND name LIKE 'BENCHMARK: Identity Layer%'
    ORDER BY created_at DESC
    LIMIT 2
\"\"\")
rows = cur.fetchall()
cur.close()
conn.close()

if len(rows) < 2:
    print('Need at least 2 benchmarks for comparison. Collect baseline first.')
    sys.exit(1)

prev = rows[1]
curr = rows[0]

prev_c = json.loads(prev[2]) if isinstance(prev[2], str) else prev[2]
curr_c = json.loads(curr[2]) if isinstance(curr[2], str) else curr[2]

print('=' * 60)
print('  IDENTITY BENCHMARK COMPARISON')
print(f'  Previous: {prev[1][:50]}')
print(f'  Current:  {curr[1][:50]}')
print('=' * 60)

# Faults
pf = prev_c.get('faults', {})
cf = curr_c.get('faults', {})
print(f\"\"\"
FAULTS
  Total: {pf.get('total', 0)} -> {cf.get('total', 0)}
    {'🔺 INCREASE' if cf.get('total', 0) > pf.get('total', 0) else '🔽 DECREASE' if cf.get('total', 0) < pf.get('total', 0) else '➡️ STABLE'}
  Sev 5: {pf.get('by_severity', {}).get('5', 0)} -> {cf.get('by_severity', {}).get('5', 0)}
  Sev 4: {pf.get('by_severity', {}).get('4', 0)} -> {cf.get('by_severity', {}).get('4', 0)}
\"\"\")

# Checkpoints
pc = prev_c.get('checkpoints', {})
cc = curr_c.get('checkpoints', {})
print(f\"\"\"
CHECKPOINTS
  Total: {pc.get('total', 0)} -> {cc.get('total', 0)}
  Completion rate: {pc.get('completion_rate', 0)}% -> {cc.get('completion_rate', 0)}%
  Pending: {pc.get('pending', 0)} -> {cc.get('pending', 0)}
\"\"\")

# Tech KB
pt = prev_c.get('tech_kb', {})
ct = curr_c.get('tech_kb', {})
print(f\"\"\"
TECH KB
  Total entries: {pt.get('total', 0)} -> {ct.get('total', 0)}
  Provenance: {pt.get('provenance_pct', 0)}% -> {ct.get('provenance_pct', 0)}%
\"\"\")
"
```

## Report Structure

Output format:
```
IDENTITY BENCHMARK — <date>

FAULTS
  Total: N -> N  (🔺/🔽/➡️)
  New faults: <list types>
  Recurring: <fault types that appeared again>

CHECKPOINTS
  Created: N
  Completion rate: N%
  Avg actions per checkpoint: N

TECH KB
  Growth: N entries
  Provenance: N%
  Top domains: <list>

TOKENS (if available)
  Avg per checkpoint: N input / N output
  Total estimated: N

CONCLUSION
  Improved: <areas>
  Regressed: <areas>
  Attention needed: <areas>
```

## When to Run

- **Weekly**: full benchmark (cron suggestion: `0 9 * * 1`)
- **On change**: run comparison before/after any identity layer modification
- **On fault cluster**: if 3+ faults registered in same session, run diagnostic

## Related
- `identity-publish` — for syncing improvements to onboarding repo
- `contrastive_skill_discovery.py` — for gap analysis
- `link_session_provenance.py` — for provenance tracking
