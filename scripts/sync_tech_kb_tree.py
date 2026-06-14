#!/usr/bin/env python3
"""
sync_tech_kb_tree.py — Sincroniza tech_knowledge_base (pgvector) com filesystem tree.

Modos:
  --sync-fs         : banco -> filesystem (stubs + INDEX.md). Padrao.
  --update-paths    : define coluna `path` no pgvector para TODAS as entradas.
  --update-parents  : cria entries "diretorio" no pgvector e define parent_id.
  --dry-run         : mostra o que faria sem executar.
  --all             : executa sync-fs + update-paths + update-parents em sequencia.

Uso:
  python3 sync_tech_kb_tree.py --sync-fs [--dry-run]
  python3 sync_tech_kb_tree.py --update-paths [--dry-run]
  python3 sync_tech_kb_tree.py --all [--dry-run]
"""
import sys, os, json, argparse, re
from datetime import datetime

sys.path.insert(0, os.path.expanduser('~/.hermes/scripts'))
from identity_db import connect

TREE_ROOT = os.path.expanduser('~/.hermes/tech_kb_tree')

# ──────────────────────────────────────────────────────────────
# MAPEAMENTO FINAL: categoria -> diretorio base
# ──────────────────────────────────────────────────────────────
CATEGORY_DIR_BASE = {
    'algorithm':    'embedded/puzzles',
    'pattern':      'hermes-agent/patterns',
    'spec':         'hermes-agent/spec',
    'discovery':    'identity/discoveries',
    'diagnosis':    'recamera/faults',
    'recipe':       'recamera/recipes',
    'firmware':     'embedded',
    'embedded':     'embedded',
    'hardware':     'embedded',
    'protocol':     'hermes-agent/protocols',
    'benchmark':    'identity/benchmarks',
    'checkpoint':   'recamera',
    'status':       'recamera',
    'recamera':     'recamera',
    'agent_self_identity': 'identity/meta',
    'proposal':     'identity/meta',
    'alert':        'infra',
    'workflow':     'general',
    'recmem':       'identity/benchmarks',
}

# ──────────────────────────────────────────────────────────────
# SPLITTING RULES: palavras-chave para desambiguar 'reference' e 'pitfall'
# ──────────────────────────────────────────────────────────────
REFERENCE_RULES = [
    (r'recamera|sscma|supervisor|node.red|overlayfs|jmuxer|ffmpeg'
     r'|pipeline|recamera.app|cvitek|yolo|boot|init.script|mqtt.frame',  'recamera'),
    (r'timer|nicolau|bombtimer|bomb.timer',   'embedded/puzzles/timer-nicolau'),
    (r'hermes|identity.db|pgvector|skill|plugin|curator|config.yaml'
     r'|protocolo.de.memoria|auto.fix.bugs',  'hermes-agent'),
    (r'supabase|ob1|open.brain|mcp.supabase', 'supabase'),
    (r'npc|simulation|tutorial|game.design',   'research/game-design'),
    (r'sylvia|kardamomo',                     'art/sylvia-sanchez'),
    (r'home.assistant.green|broker.mqtt',    'infra/home-assistant'),
    (r'museu',                                'research'),
    (r'teoria.humoral|hipocrates|galeno',     'research/psychology'),
    (r'escape.room.core|escape.room',         'embedded/puzzles'),
    (r'contato|bruno',                        'general/contacts'),
    (r'toc|indice.mestre',                    'identity/benchmarks'),
    (r'fabio.passerini|orange.pi.pc|wiringop|orange.pi', 'embedded'),
    (r'sfx|regra.sfx',                        'embedded/puzzles/sfx'),
    (r'sdl2|kmsdrm',                          'embedded'),
    (r'procedimento',                         'general'),
    (r'config.json',                          'embedded/puzzles/timer-nicolau'),
    (r'm5unified|m5stack|i2s|playwav',                          'embedded'),
    (r'mastermind|simonsays|ballmaze|cyclone|roulette|bombtimer|connectwires'
     r'|keypad|mastercontroller|multipuzzle|universalcontroller'
     r'|vintageradio|radio.?clock|reactor.?control|universalunique'
     r'|rotarydial|pulse.?timing|propicker|puzzle.?configurator|discada', 'embedded/puzzles'),
    (r'escaperoomcore|escape.room',                              'embedded/puzzles'),
    (r'mindmaze',                                                 'embedded/puzzles/mindmaze'),
    (r'regra.permanente|preferencia.de.trabalho|diretiva.de.trabalho', 'general/rules'),
    (r'arduino.cli|setup.arduino',                               'embedded'),
    (r'radxa.cred|sync.script.radxa|radxa.openclaw',              'infra'),
    (r'home.assistant.mqtt',                                     'infra/home-assistant'),
    (r'workflow.orçamento|orcamento',                            'general/workflows'),
    (r'produto.catalog|product.catalog|career.tracker|mcp.keys|migração.mcp', 'general'),
    (r'cl.bench|userharness',                                             'research/papers'),
    (r'diagnóstico.*embedding|diagnóstico.comparativo',                   'hermes-agent'),
    (r'digna|cia.teatral',                                                'general/contacts'),
    (r'fluxo.de.curadoria|triagem.*thoughts',                             'identity/workflow'),
    (r'handback|curador.*fase',                                           'identity/discoveries'),
    (r'home.assistant.*mqtt|home.assistant.*doméstico',                   'infra/home-assistant'),
    (r'identidade.fixa|arquitetura.de.4.camadas',                         'identity/meta'),
    (r'ociosas|triagem.*arduino',                                         'embedded'),
    (r'plano.futuro.*puzzle|puzzlebase|abstração.*puzzle',                'embedded/puzzles'),
    (r'preferência.do.usuário|preferencia.do.usuario',                    'general/rules'),
    (r'proxy.rust|proxy.rust.funcional',                                  'hermes-agent'),
]

PITFALL_RULES = [
    (r'recamera|sscma|supervisor|node.red|overlay|pipeline', 'recamera/faults'),
    (r'c..write_file|escape',                                 'general/pitfalls/cpp'),
    (r'supabase|rest.api|curl',                               'supabase/pitfalls'),
    (r'ollama',                                                'infra/pitfalls'),
    (r'github|gpg|ssh|wsl',                                   'hermes-agent/pitfalls'),
    (r'cmd.file|separator|topico.mqtt|mqtt.bridge',           'embedded/puzzles/pitfalls'),
    (r'redact|secret',                                         'hermes-agent/pitfalls'),
    (r'regra:|status.automatico|telegram|timeout',             'general/pitfalls'),
    (r'cardputer|audio|i2s',                                   'embedded/pitfalls'),
    (r'arduino|esphome|framework',                            'embedded/pitfalls'),
    (r'pitfall.de.procedimento|insistir',                      'identity/faults'),
    (r'metodologia|aprendizado|projeto.piloto',                'general/pitfalls'),
    (r'deepseek|tui|open.brain',                               'hermes-agent/pitfalls'),
    (r'bug.estrutural',                                        'hermes-agent/pitfalls'),
    (r'sqlite|sessiondb',                                      'hermes-agent/pitfalls'),
    (r'armbian|dhcp|rede|wifi',                                'infra/pitfalls'),
]

# ──────────────────────────────────────────────────────────────
# UTILITIES
# ──────────────────────────────────────────────────────────────
def ensure_dir(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)

def safe_filename(name, maxlen=60):
    """Gera nome de arquivo seguro a partir do nome da entry."""
    safe = name.lower().replace(' ', '-').replace('—', '-').replace('–', '-')
    safe = re.sub(r'[^a-z0-9_\-]', '', safe)
    safe = re.sub(r'-+', '-', safe).strip('-')
    return safe[:maxlen] or 'untitled'

def resolve_tags(tags):
    if isinstance(tags, list):
        return tags
    if isinstance(tags, str):
        try:
            return json.loads(tags)
        except (json.JSONDecodeError, TypeError):
            return [tags] if tags else []
    return []

def infer_target_dir(entry):
    """Define diretorio alvo para uma entry, com splitting para reference/pitfall."""
    name = entry['name']
    category = entry.get('category', '')
    name_l = name.lower()
    tags = [t.lower() for t in resolve_tags(entry.get('tags', []))]
    combined = name_l + ' ' + ' '.join(tags)

    # Override rules: certas tags sobrescrevem o diretorio base
    if re.search(r'recamera|sg200|cvitek', combined) and category not in ('algorithm', 'pattern'):
        return 'recamera'
    if re.search(r'timer|nicolau', combined):
        return 'embedded/puzzles/timer-nicolau'

    if category == 'reference':
        for pattern, target in REFERENCE_RULES:
            if re.search(pattern, name_l):
                return target
        return 'general/misc'

    if category == 'pitfall':
        for pattern, target in PITFALL_RULES:
            if re.search(pattern, name_l):
                return target
        return 'general/pitfalls'

    # Categorias com mapeamento direto
    return CATEGORY_DIR_BASE.get(category, 'outros')

def resolve_path(entry_idx, entries):
    """Resolve path completo para entry: usa db_path se existir, senao infere."""
    if entries[entry_idx]['db_path']:
        return entries[entry_idx]['db_path']
    target = infer_target_dir(entries[entry_idx])
    fname = safe_filename(entries[entry_idx]['name']) + '.md'
    return f'{target}/{fname}'

def build_stub(entry):
    """Gera conteudo do arquivo stub com mais contexto para busca."""
    content = entry.get('content', {})
    if isinstance(content, str):
        try:
            content = json.loads(content)
        except (json.JSONDecodeError, TypeError):
            content = {'raw': content[:500]}
    
    # Extrair texto buscavel: synthesis + plano + descricao + contexto
    searchable_parts = []
    if isinstance(content, dict):
        for key in ['synthesis', 'resumo', 'descricao', 'contexto', 'resumo_hORMA',
                     'principios', 'sintese', 'motivos', 'decisao']:
            val = content.get(key, '')
            if isinstance(val, str) and val:
                searchable_parts.append(val)
            elif isinstance(val, dict):
                searchable_parts.append(str(val)[:300])

    synthesis = ' | '.join(searchable_parts)[:800] if searchable_parts else '(sem descricao)'

    tags = resolve_tags(entry.get('tags', []))
    tag_str = ', '.join(tags[:8])
    if len(tags) > 8:
        tag_str += ', ...'

    return f"""# {entry['name']}

**UUID:** `{entry['id']}`
**Categoria:** {entry.get('category', '?')}
**Tags:** {tag_str}
**Criado:** {entry.get('created_at', '?')}
**Fonte:** {entry.get('source', '?')}

{synthesis[:600] if synthesis else '(sem resumo)'}

---
*Sync automático em {datetime.now().strftime('%d/%m/%Y %H:%M')}*
"""

def build_index(entries_in_dir, dir_path):
    """Gera INDEX.md para um diretorio."""
    rel = os.path.relpath(dir_path, TREE_ROOT)
    title = 'Tech KB — Raiz' if rel == '.' else f'Tech KB — {rel.replace("/", " → ")}'
    lines = [f'# {title}\n', f'_{len(entries_in_dir)} entradas — atualizado {datetime.now().strftime("%d/%m/%Y %H:%M")}_\n']

    cats = {}
    for e in entries_in_dir:
        cats.setdefault(e.get('category', 'outros'), []).append(e)
    for cat in sorted(cats.keys()):
        lines.append(f'\n## {cat.upper()}\n')
        for e in sorted(cats[cat], key=lambda x: x.get('name', '')):
            eid = str(e['id'])[:12]
            tags = resolve_tags(e.get('tags', []))
            tstr = ', '.join(tags[:4]) if tags else ''
            lines.append(f'- **{e["name"]}** `[{eid}]`' + (f' _{tstr}_' if tstr else ''))
        lines.append('')

    subdirs = [d for d in os.listdir(dir_path)
               if os.path.isdir(os.path.join(dir_path, d)) and d != '.git'] if os.path.isdir(dir_path) else []
    if subdirs:
        lines.append('\n## Subdiretorios\n')
        for d in sorted(subdirs):
            child_idx = os.path.join(dir_path, d, 'INDEX.md')
            lines.append(f'- [{d}/]({d}/INDEX.md)' if os.path.exists(child_idx) else f'- {d}/')
    return '\n'.join(lines)

# ──────────────────────────────────────────────────────────────
# MODOS DE OPERACAO
# ──────────────────────────────────────────────────────────────

def load_all_entries():
    """Carrega todas as entries do tech_kb."""
    conn = connect()
    cur = conn.cursor()
    cur.execute("""
        SELECT id, name, category, content, tags, source, notes, status,
               created_at, path
        FROM agent_identity.tech_knowledge_base
        ORDER BY created_at DESC
    """)
    entries = []
    for row in cur.fetchall():
        entries.append({
            'id': str(row[0]),
            'name': row[1],
            'category': row[2],
            'content': row[3],
            'tags': row[4],
            'source': row[5] or '',
            'notes': row[6] or '',
            'status': row[7] or 'active',
            'created_at': str(row[8])[:19] if row[8] else '',
            'db_path': row[9] or '',
        })
    cur.close()
    conn.close()
    return entries

def sync_fs(dry_run=False):
    """Modo A: banco -> filesystem (stubs + INDEX.md)."""
    entries = load_all_entries()
    by_dir = {}

    for i, e in enumerate(entries):
        rel_path = resolve_path(i, entries)
        filepath = os.path.join(TREE_ROOT, rel_path)
        by_dir.setdefault(os.path.dirname(filepath), []).append(e)
        stub = build_stub(e)
        if dry_run:
            print(f'[DRY-RUN] {filepath}')
        else:
            ensure_dir(filepath)
            with open(filepath, 'w') as f:
                f.write(stub)
            print(f'[OK]  {rel_path}')

    for dir_path, dir_entries in by_dir.items():
        ensure_dir(os.path.join(dir_path, '.keep'))
        index_path = os.path.join(dir_path, 'INDEX.md')
        index_content = build_index(dir_entries, dir_path)
        if dry_run:
            print(f'[DRY-RUN] INDEX: {os.path.relpath(index_path, TREE_ROOT)}')
        else:
            with open(index_path, 'w') as f:
                f.write(index_content)
            print(f'[IDX] {os.path.relpath(index_path, TREE_ROOT)}')

    print(f'\n--- Synced: {len(entries)} entries in {len(by_dir)} dirs ---')

def update_paths(dry_run=False):
    """Modo B: define coluna `path` no pgvector para TODAS as entradas."""
    entries = load_all_entries()
    conn = connect()
    cur = conn.cursor()
    updated = 0

    for i, e in enumerate(entries):
        rel_path = resolve_path(i, entries)
        if e['db_path'] != rel_path:
            if dry_run:
                print(f'[DRY-RUN] path: {e["name"][:50]} -> {rel_path}')
            else:
                cur.execute(
                    "UPDATE agent_identity.tech_knowledge_base SET path = %s WHERE id = %s",
                    (rel_path, e['id'])
                )
                updated += 1
                print(f'[PATH] {rel_path}  ({e["name"][:40]})')

    if not dry_run and updated:
        conn.commit()
    conn.close()
    print(f'\n--- Paths atualizados: {updated} de {len(entries)} ---')

def update_parents(dry_run=False):
    """Modo C: cria entries 'diretorio' no pgvector e define parent_id."""
    entries = load_all_entries()
    conn = connect()
    cur = conn.cursor()

    # 1. Descobrir todos os diretorios unicos a partir dos paths
    directories = set()
    for i, e in enumerate(entries):
        rel_path = resolve_path(i, entries)
        parts = rel_path.split('/')
        for depth in range(1, len(parts)):
            dir_path = '/'.join(parts[:depth])
            directories.add(dir_path)

    # 2. Para cada diretorio, checar se ja existe entry com path igual
    #    Se nao, criar entry virtual
    existing_dir_paths = set()
    for e in entries:
        if e.get('db_path', '').endswith('.md'):
            dir_part = os.path.dirname(e['db_path'])
            if dir_part:
                existing_dir_paths.add(dir_part)

    created = 0
    for d in sorted(directories):
        dir_entry_path = d  # The directory itself (no .md file)
        # Check if any entry has a path starting with this directory
        if dir_entry_path in existing_dir_paths:
            continue  # Already has entries, no need for virtual dir

        # Create virtual directory entry
        dir_name = os.path.basename(d)
        dir_title = dir_name.replace('-', ' ').replace('_', ' ').title()
        if dry_run:
            print(f'[DRY-RUN] Criaria diretorio: {d} -> "{dir_title}"')
        else:
            # Insert directory entry
            cur.execute("""
                INSERT INTO agent_identity.tech_knowledge_base
                    (name, category, content, tags, source, notes, status, path)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
            """, (
                f'📁 {dir_title}',
                'directory',
                json.dumps({'synthesis': f'Diretorio virtual para {d}', 'type': 'directory'}),
                json.dumps([f'dir:{d}']),
                'auto-gerado por sync_tech_kb_tree.py --update-parents',
                f'Diretorio virtual criado em {datetime.now().strftime("%d/%m/%Y")}',
                'active',
                d + '/INDEX.md'
            ))
            dir_id = cur.fetchone()[0]
            created += 1
            print(f'[DIR] {d} -> {dir_title} (id={str(dir_id)[:12]})')

    if not dry_run and created:
        conn.commit()

    # 3. Agora definir parent_id para entries com base no path
    #    Entries em subdiretorios recebem parent_id da entry diretorio mais proxima
    #    Carregar diretorios criados/mapeados
    cur.execute("""
        SELECT id, path FROM agent_identity.tech_knowledge_base
        WHERE path LIKE '%INDEX.md' OR category = 'directory'
    """)
    dir_entries = {}
    for r in cur.fetchall():
        p = r[1]
        if p:
            dir_entries[os.path.dirname(p)] = r[0]

    parent_updated = 0
    for i, e in enumerate(entries):
        rel_path = resolve_path(i, entries)
        eid = e['id']
        parts = rel_path.split('/')
        if len(parts) <= 1:
            continue  # Top-level, no parent

        parent_path = '/'.join(parts[:-1])
        parent_id = dir_entries.get(parent_path)
        if parent_id:
            if dry_run:
                print(f'[DRY-RUN] parent_id: {e["name"][:40]} -> {str(parent_id)[:12]}')
            else:
                cur.execute(
                    "UPDATE agent_identity.tech_knowledge_base SET parent_id = %s WHERE id = %s",
                    (parent_id, eid)
                )
                parent_updated += 1

    if not dry_run and parent_updated:
        conn.commit()
    conn.close()

    if dry_run:
        print(f'\n--- Diretorios: {created} criados, Parents: {parent_updated} entries ---')
    else:
        print(f'\n--- Diretorios criados: {created}, Parents atribuidos: {parent_updated} ---')

# ──────────────────────────────────────────────────────────────
# CLI
# ──────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description='Sync tech_kb <-> filesystem tree')
    parser.add_argument('--sync-fs', action='store_true', help='Banco -> filesystem (stubs + INDEX)')
    parser.add_argument('--update-paths', action='store_true', help='Atualizar coluna path no pgvector')
    parser.add_argument('--update-parents', action='store_true', help='Criar diretorios + parent_id no pgvector')
    parser.add_argument('--all', action='store_true', help='Executa sync-fs + update-paths + update-parents')
    parser.add_argument('--dry-run', action='store_true', help='Apenas mostrar o que faria')
    args = parser.parse_args()

    if args.all or not any([args.sync_fs, args.update_paths, args.update_parents]):
        # Default: all modes
        run_modes = ['sync_fs', 'update_paths', 'update_parents']
    else:
        run_modes = []
        if args.sync_fs:
            run_modes.append('sync_fs')
        if args.update_paths:
            run_modes.append('update_paths')
        if args.update_parents:
            run_modes.append('update_parents')

    for mode in run_modes:
        print(f'\n{"="*60}')
        print(f'  MODO: {mode}')
        print(f'{"="*60}')
        if mode == 'sync_fs':
            sync_fs(dry_run=args.dry_run)
        elif mode == 'update_paths':
            update_paths(dry_run=args.dry_run)
        elif mode == 'update_parents':
            update_parents(dry_run=args.dry_run)

if __name__ == '__main__':
    main()
