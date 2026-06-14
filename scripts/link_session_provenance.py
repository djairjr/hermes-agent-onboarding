#!/usr/bin/env python3
"""
link_session_provenance.py — Vincula tech_kb entries a session_ids.

Usa FTS5 do lcm.db (session_search) para backfill real.

Modos:
  --backfill   : Busca sessions relacionadas para entries sem session_ids
  --show       : Mostra estatisticas de provenance
  --search     : Busca sessions relacionadas a uma query especifica

Uso:
  python3 link_session_provenance.py --backfill [--dry-run]
  python3 link_session_provenance.py --show
  python3 link_session_provenance.py --search "sscma-node camera"
"""
import sys, os, json, argparse, re, sqlite3
from datetime import datetime, timezone
from collections import defaultdict

sys.path.insert(0, os.path.expanduser('~/.hermes/scripts'))
from identity_db import connect

LCM_DB = os.path.expanduser('~/.hermes/lcm.db')
SESSIONS_JSON = os.path.expanduser('~/.hermes/sessions/sessions.json')

STOPWORDS = {'de', 'da', 'do', 'em', 'para', 'com', 'um', 'uma', 'os', 'as',
             'e', 'a', 'o', 'no', 'na', 'dos', 'das', 'por', 'via', 'em',
             'seu', 'sua', 'que', 'é', 'são', 'como', 'mais', 'já', 'foi',
             'v1', 'v2', 'v3', 'v4', 'v5', 'v6', 'v7', 'v8', 'v9', 'v10',
             'via', '01', '02', '03', '04', '05', '06', '07', '08', '09', '10',
             'com', 'para', 'por', 'são', 'mais', 'the', 'and', 'for'}

def extract_keywords(name, max_kw=5):
    """Extrai keywords relevantes do nome da entry para busca FTS5."""
    name_l = name.lower()
    name_l = re.sub(r'\([^)]*\)', '', name_l)
    name_l = re.sub(r'[—–\-:,.!?;]', ' ', name_l)
    name_l = re.sub(r'[^a-z0-9\s]', '', name_l)
    words = [w.strip() for w in name_l.split() if w.strip()]
    significant = [w for w in words if w not in STOPWORDS and len(w) > 2 and not w.isdigit()]
    return ' '.join(significant[:max_kw])

def load_sessions_meta():
    """Carrega metadados das sessions do JSON."""
    if not os.path.exists(SESSIONS_JSON):
        return {}
    with open(SESSIONS_JSON) as f:
        data = json.load(f)
    sessions = {}
    for key, info in data.items():
        sid = info.get('session_id', '')
        created = info.get('created_at', '')[:10]
        display = info.get('display_name', '')
        sessions.setdefault(created, []).append({
            'session_id': sid,
            'display': display,
            'created_at': info.get('created_at', ''),
        })
    return sessions

def search_lcm(query, limit=5):
    """Busca no FTS5 do lcm.db por sessions relacionadas a query."""
    if not os.path.exists(LCM_DB):
        return []
    try:
        db = sqlite3.connect(LCM_DB)
        db.row_factory = sqlite3.Row
        cur = db.cursor()
        # Buscar em summary_nodes (resumos de sessao) e messages
        results = []
        # Tenta FTS5 em nodes_fts (summaries)
        try:
            cur.execute("""
                SELECT DISTINCT n.session_id, n.summary, n.created_at
                FROM nodes_fts f
                JOIN summary_nodes n ON f.rowid = n.node_id
                WHERE nodes_fts MATCH ?
                ORDER BY rank
                LIMIT ?
            """, (query, limit))
            for r in cur.fetchall():
                results.append({
                    'session_id': r['session_id'],
                    'summary': r['summary'][:200],
                    'source': 'summary',
                    'timestamp': r['created_at'],
                })
        except Exception as e:
            pass

        # Tenta FTS5 em messages_fts (conteudo bruto)
        try:
            cur.execute("""
                SELECT DISTINCT m.session_id, m.content, m.timestamp
                FROM messages_fts f
                JOIN messages m ON f.rowid = m.store_id
                WHERE messages_fts MATCH ?
                ORDER BY rank
                LIMIT ?
            """, (query, limit))
            for r in cur.fetchall():
                results.append({
                    'session_id': r['session_id'],
                    'summary': r['content'][:200],
                    'source': 'message',
                    'timestamp': r['timestamp'],
                })
        except Exception as e:
            pass

        db.close()
        # Deduplicar por session_id
        seen = set()
        unique = []
        for r in results:
            if r['session_id'] not in seen:
                seen.add(r['session_id'])
                unique.append(r)
        return unique[:limit]
    except Exception as e:
        print(f"Erro ao buscar no lcm.db: {e}", file=sys.stderr)
        return []

def show_provenance():
    """Mostra estatisticas de provenance."""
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
        SELECT id, name, category, created_at
        FROM agent_identity.tech_knowledge_base
        WHERE session_ids IS NULL OR jsonb_array_length(session_ids) = 0
        ORDER BY created_at DESC LIMIT 10
    """)
    orphans = cur.fetchall()
    cur.close()
    conn.close()

    print("=" * 60)
    print("  PROVENANCE TRACKING — ESTATISTICAS")
    print("=" * 60)
    print(f"  Total entries:        {total}")
    print(f"  Com session_ids:      {with_prov} ({with_prov/total*100:.1f}%)")
    print(f"  Sem session_ids:      {total - with_prov} ({(total-with_prov)/total*100:.1f}%)")

    if orphans:
        print(f"\n  Amostra de orfas (10 mais recentes):")
        for r in orphans:
            print(f"    {str(r[0])[:12]} [{r[2]:15s}] {r[1][:60]}")

    # Provenance por dominio
    print(f"\n  Distribuicao por path (top 5):")
    cur2 = connect().cursor()
    cur2.execute("""
        SELECT split_part(path, '/', 1) as domain, COUNT(*) as total,
               COUNT(*) FILTER (WHERE session_ids IS NOT NULL AND jsonb_array_length(session_ids) > 0) as com_prov
        FROM agent_identity.tech_knowledge_base
        WHERE path IS NOT NULL AND path != ''
        GROUP BY domain
        ORDER BY total DESC LIMIT 5
    """)
    for r in cur2.fetchall():
        print(f"    {r[0]:30s} {r[1]:3d} entries, {r[2]:3d} com provenance")
    cur2.close()

def backfill(dry_run=False):
    """Backfill real: busca sessions no lcm.db FTS5 para cada entry orfa."""
    conn = connect()
    cur = conn.cursor()
    cur.execute("""
        SELECT id, name, category, created_at, session_ids
        FROM agent_identity.tech_knowledge_base
        WHERE session_ids IS NULL OR jsonb_array_length(session_ids) = 0
        ORDER BY created_at DESC
    """)
    entries = cur.fetchall()
    sessions_by_date = load_sessions_meta()

    print(f"Entries para backfill: {len(entries)}")
    updated = 0
    no_match = 0

    for e in entries:
        eid = e[0]
        name = e[1]
        created = e[3]
        keywords = extract_keywords(name)

        if not keywords or len(keywords) < 3:
            continue

        # Buscar no FTS5 do lcm.db
        matches = search_lcm(keywords, limit=3)
        found_ids = []

        if matches:
            found_ids = [m['session_id'] for m in matches]
        else:
            # Fallback: usar data de criacao como hint
            if created:
                dt = created
                if isinstance(dt, str):
                    date_key = dt[:10]
                else:
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    date_key = dt.strftime('%Y-%m-%d')

                # Buscar sessions desta data
                date_sessions = sessions_by_date.get(date_key, [])
                for s in date_sessions:
                    found_ids.append(s['session_id'])

        if found_ids:
            if dry_run:
                print(f"[DRY-RUN] {name[:55]:55s} -> {found_ids[0][:25]}")
            else:
                cur.execute(
                    """UPDATE agent_identity.tech_knowledge_base
                       SET session_ids = %s::jsonb WHERE id = %s""",
                    (json.dumps(found_ids[:3]), eid)
                )
                updated += 1
        else:
            no_match += 1
            if dry_run:
                print(f"[DRY-RUN][SEM MATCH] {name[:60]}")

    if not dry_run and updated:
        conn.commit()
    conn.close()
    print(f"\nAtualizadas: {updated}, Sem match: {no_match}")

def search_sessions(query):
    """Busca sessions relacionadas a uma query."""
    matches = search_lcm(query, limit=10)
    if not matches:
        print(f"Nenhuma session encontrada para '{query}'")
        return
    print(f"Sessions relacionadas a '{query}':\n")
    for m in matches:
        sid = m['session_id']
        summ = m['summary'][:150]
        print(f"  [{sid[:25]}..] {summ}")
        print()

def main():
    parser = argparse.ArgumentParser(description='Link tech_kb entries to session provenance')
    parser.add_argument('--backfill', action='store_true', help='Backfill de session_ids via FTS5')
    parser.add_argument('--show', action='store_true', help='Mostrar estatisticas')
    parser.add_argument('--search', type=str, help='Buscar sessions para uma query')
    parser.add_argument('--dry-run', action='store_true', help='Apenas mostrar')
    args = parser.parse_args()

    if args.search:
        search_sessions(args.search)
    elif args.show:
        show_provenance()
    elif args.backfill:
        backfill(dry_run=args.dry_run)
    else:
        show_provenance()

if __name__ == '__main__':
    main()
