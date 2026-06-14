#!/usr/bin/env python3
"""
contrastive_skill_discovery.py — Skill evolution inspirado em HORMA.

Modos:
  --report     : Gera relatorio de cobertura por dominio
  --gaps       : Detecta possiveis gaps (entradas similares, dominios sub-representados)
  --consolidate: Sugere consolidacao de entradas duplicadas ou similares

Uso:
  python3 contrastive_skill_discovery.py --report
  python3 contrastive_skill_discovery.py --gaps
  python3 contrastive_skill_discovery.py --consolidate
"""
import sys, os, json, argparse
from datetime import datetime
from collections import defaultdict

sys.path.insert(0, os.path.expanduser('~/.hermes/scripts'))
from identity_db import connect

TREE_ROOT = os.path.expanduser('~/.hermes/tech_kb_tree')

def resolve_tags(tags):
    if isinstance(tags, list): return tags
    if isinstance(tags, str):
        try: return json.loads(tags)
        except: return [tags] if tags else []
    return []

def load_entries():
    conn = connect()
    cur = conn.cursor()
    cur.execute("""
        SELECT id, name, category, content, tags, source, notes, status,
               created_at, path, parent_id, session_ids
        FROM agent_identity.tech_knowledge_base
        ORDER BY category, name
    """)
    entries = []
    for row in cur.fetchall():
        entries.append({
            'id': str(row[0]), 'name': row[1], 'category': row[2],
            'content': row[3], 'tags': resolve_tags(row[4]),
            'source': row[5] or '', 'notes': row[6] or '',
            'status': row[7] or 'active',
            'created_at': str(row[8])[:10] if row[8] else '',
            'path': row[9] or '',
            'parent_id': str(row[10])[:12] if row[10] else '',
            'session_ids': row[11] or [],
        })
    cur.close()
    conn.close()
    return entries

def report():
    """Gera relatorio de cobertura por dominio."""
    entries = load_entries()

    # Dominio a partir do path
    by_domain = defaultdict(list)
    for e in entries:
        path = e['path']
        if not path:
            by_domain['(sem path)'].append(e)
        else:
            domain = path.split('/')[0]
            by_domain[domain].append(e)

    print("=" * 60)
    print("  RELATORIO DE COBERTURA TECH_KB")
    print(f"  {datetime.now().strftime('%d/%m/%Y %H:%M')}")
    print("=" * 60)
    print(f"\nTotal entries: {len(entries)}\n")

    for domain in sorted(by_domain.keys(), key=lambda d: -len(by_domain[d])):
        dom_entries = by_domain[domain]
        # Subdiretorios
        subdirs = defaultdict(list)
        for e in dom_entries:
            parts = e['path'].split('/')
            sub = '/'.join(parts[1:-1]) if len(parts) > 2 else '(raiz)'
            subdirs[sub].append(e)

        print(f"\n{'─'*50}")
        print(f"  {domain.upper()}/  ({len(dom_entries)} entries)")
        print(f"{'─'*50}")
        for sub in sorted(subdirs.keys(), key=lambda s: -len(subdirs[s])):
            sub_entries = subdirs[sub]
            print(f"    {sub + '/':35s} {len(sub_entries):3d} entries")
            # Amostra
            cats = defaultdict(int)
            for e in sub_entries:
                cats[e['category']] += 1
            cat_str = ', '.join(f'{c}={n}' for c, n in sorted(cats.items(), key=lambda x: -x[1])[:3])
            print(f"    {'':35s} categorias: {cat_str}")

    # Cobertura de provenance
    with_prov = sum(1 for e in entries if e.get('session_ids') and len(e['session_ids']) > 0)
    print(f"\n\nProvenance (com session_ids): {with_prov}/{len(entries)} ({with_prov/len(entries)*100:.0f}%)")

def gaps():
    """Detecta possiveis gaps."""
    entries = load_entries()
    names_lower = {e['name'].lower(): e for e in entries}

    # 1. Entradas com nomes muito similares (possivel duplicata)
    print("=" * 60)
    print("  ANALISE DE GAPS")
    print("=" * 60)

    # Detectar similares pelo inicio do nome
    seen = set()
    print(f"\n--- Possiveis duplicatas/similares ---")
    for e in sorted(entries, key=lambda x: x['name']):
        name = e['name'].lower()
        # Pegar primeiros 30 chars como fingerprint
        fp = name[:30]
        if fp in seen:
            print(f"  SIMILAR: {name[:60]}")
            print(f"           id={e['id'][:12]} path={e['path']}")
        seen.add(fp)

    # 2. Entradas sem path (nao classificadas)
    no_path = [e for e in entries if not e['path']]
    if no_path:
        print(f"\n--- Entradas sem path ({len(no_path)}) ---")
        for e in no_path[:5]:
            print(f"  [{e['category']:15s}] {e['name'][:60]}")

    # 3. Entradas sem session_ids
    no_prov = [e for e in entries if not e.get('session_ids') or len(e['session_ids']) == 0]
    if no_prov:
        print(f"\n--- Entradas sem provenance ({len(no_prov)}) ---")
        print(f"  Execute: python3 link_session_provenance.py --backfill")

    print()

def consolidate():
    """Sugere consolidacoes."""
    entries = load_entries()

    print("=" * 60)
    print("  SUGESTOES DE CONSOLIDACAO")
    print("=" * 60)

    # Entradas com mesmo nome (duplicatas exatas)
    by_name = defaultdict(list)
    for e in entries:
        by_name[e['name']].append(e)

    dupes = {k: v for k, v in by_name.items() if len(v) > 1}
    if dupes:
        print(f"\n--- Duplicatas exatas ({len(dupes)} grupos) ---")
        for name, es in dupes.items():
            print(f"  '{name[:60]}'")
            for e in es:
                print(f"    id={e['id'][:12]} cat={e['category']:15s} path={e['path']}")

    # Dominios com poucas entradas
    by_domain = defaultdict(list)
    for e in entries:
        path = e['path']
        domain = path.split('/')[0] if path else '(sem path)'
        by_domain[domain].append(e)

    thin = {d: es for d, es in by_domain.items() if len(es) < 5 and d not in ('(sem path)', 'outros')}
    if thin:
        print(f"\n--- Dominios com poucas entradas (<5) ---")
        for d, es in sorted(thin.items(), key=lambda x: -len(x[1])):
            print(f"  {d:30s} {len(es)} entries")

    print()

def main():
    parser = argparse.ArgumentParser(description='Contrastive skill discovery for tech_kb')
    parser.add_argument('--report', action='store_true', help='Relatorio de cobertura')
    parser.add_argument('--gaps', action='store_true', help='Detectar gaps')
    parser.add_argument('--consolidate', action='store_true', help='Sugerir consolidacoes')
    args = parser.parse_args()

    if args.gaps:
        gaps()
    elif args.consolidate:
        consolidate()
    else:
        report()

if __name__ == '__main__':
    main()
