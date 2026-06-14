#!/usr/bin/env python3
"""
fold_checkpoint.py — Information folding pos-closure (HIPIF-inspired).

Quando um checkpoint e fechado, este script "folda" o historico de execucao
em um registro compacto no campo folded_summary, contendo:
  - execution_summary: resumo do que aconteceu (2-4 frases)
  - num_actions: total de acoes executadas
  - terminal_observation: ultima observacao antes do fechamento
  - session_ref: session_id para provenance
  - loops_detected: numero de loops detectados
  - execution_quality: score heuristico 0-1

Uso:
  python3 fold_checkpoint.py <checkpoint_id> [--summary "texto"]
  python3 fold_checkpoint.py <checkpoint_id> --auto
  python3 fold_checkpoint.py --list-pending
"""
import sys, os, json, argparse
from datetime import datetime

sys.path.insert(0, os.path.expanduser('~/.hermes/scripts'))
from identity_db import connect, update_checkpoint

def get_checkpoint(cp_id):
    conn = connect()
    cur = conn.cursor()
    cur.execute("""
        SELECT id, territory, vector_intent, discovery, consolidated_insights,
               next_step, status, session_id, folded_summary
        FROM agent_identity.session_checkpoints
        WHERE id = %s
    """, (_resolve_uuid(cp_id) if 'resolve' in dir() else cp_id,))
    # Try as raw UUID first
    cur.execute("""
        SELECT id, territory, vector_intent, discovery, consolidated_insights,
               next_step, status, session_id, folded_summary
        FROM agent_identity.session_checkpoints
        WHERE id = %s::uuid
    """, (cp_id,))
    row = cur.fetchone()
    cur.close()
    conn.close()
    if not row:
        print(f"Checkpoint nao encontrado: {cp_id}")
        return None
    return {
        'id': str(row[0]),
        'territory': row[1],
        'vector_intent': row[2],
        'discovery': row[3] or '',
        'consolidated_insights': row[4] or '',
        'next_step': row[5] or '',
        'status': row[6],
        'session_id': row[7] or '',
        'folded_summary': row[8],
    }

def _resolve_uuid(cp_id, table='session_checkpoints'):
    """Simplified resolve: find by prefix."""
    from identity_db import connect
    conn = connect()
    cur = conn.cursor()
    cur.execute(f"""
        SELECT id FROM agent_identity.{table}
        WHERE id::text LIKE %s
        LIMIT 1
    """, (cp_id + '%',))
    row = cur.fetchone()
    cur.close()
    conn.close()
    if row:
        return row[0]
    return cp_id

def fold_checkpoint(cp_id, summary_text=None):
    """Fold a checkpoint with summary."""
    # Resolve UUID
    resolved = _resolve_uuid(cp_id)
    
    # Get current data
    cp = get_checkpoint(resolved)
    if not cp:
        return False

    if cp['status'] != 'concluida':
        print(f"Aviso: checkpoint {cp_id} nao esta concluido (status={cp['status']})")
        print("Foldando mesmo assim...")

    # Build folded summary
    if summary_text:
        execution_summary = summary_text
    else:
        # Auto-generate from existing fields
        parts = []
        if cp['vector_intent']:
            parts.append(f"Intent: {cp['vector_intent']}")
        if cp['discovery']:
            parts.append(f"Discovery: {cp['discovery']}")
        if cp['consolidated_insights']:
            parts.append(f"Insights: {cp['consolidated_insights']}")
        if cp['next_step']:
            parts.append(f"Next: {cp['next_step']}")
        execution_summary = ' | '.join(parts) if parts else '(auto-folded)'

    folded = {
        'execution_summary': execution_summary[:500],
        'num_actions': None,
        'terminal_observation': None,
        'session_ref': cp['session_id'],
        'loops_detected': None,
        'execution_quality': None,
        'folded_at': datetime.now().isoformat(),
    }

    # Merge with existing folded_summary if present
    if cp['folded_summary']:
        existing = cp['folded_summary']
        if isinstance(existing, str):
            try:
                existing = json.loads(existing)
            except:
                existing = {}
        if isinstance(existing, dict):
            existing.update(folded)
            folded = existing

    # Update
    try:
        update_checkpoint(resolved, {'folded_summary': json.dumps(folded)})
        print(f"Checkpoint {cp_id} folded.")
        print(f"  Summary: {execution_summary[:80]}...")
        print(f"  Session ref: {cp['session_id']}")
        return True
    except Exception as e:
        print(f"Erro ao fazer fold: {e}")
        return False

def list_pending():
    """Lista checkpoints concluidos sem folded_summary."""
    conn = connect()
    cur = conn.cursor()
    cur.execute("""
        SELECT id, territory, vector_intent, status
        FROM agent_identity.session_checkpoints
        WHERE status = 'concluida'
          AND (folded_summary IS NULL OR folded_summary::text = 'null')
        ORDER BY updated_at DESC
        LIMIT 20
    """)
    rows = cur.fetchall()
    cur.close()
    conn.close()
    
    if not rows:
        print("Nenhum checkpoint pendente de folding.")
        return
    
    print(f"Checkpoints concluidos sem folding ({len(rows)}):")
    for r in rows:
        print(f"  {str(r[0])[:12]} [{r[3]:12s}] {r[1][:50]}")

def main():
    parser = argparse.ArgumentParser(description='Fold checkpoint execution history (HIPIF-inspired)')
    parser.add_argument('checkpoint_id', nargs='?', help='UUID do checkpoint')
    parser.add_argument('--summary', '-s', help='Texto do folded summary')
    parser.add_argument('--auto', '-a', action='store_true', help='Auto-gerar summary dos campos existentes')
    parser.add_argument('--list-pending', '-l', action='store_true', help='Listar checkpoints pendentes de folding')
    args = parser.parse_args()

    if args.list_pending:
        list_pending()
    elif args.checkpoint_id:
        fold_checkpoint(args.checkpoint_id, args.summary)
    else:
        list_pending()

if __name__ == '__main__':
    main()
