#!/usr/bin/env python3
"""
retrieve_context.py — Agente de retrieval para tech_kb_tree.

Uso:
  # Busca textual (rapida, exata)
  python3 retrieve_context.py --query "sscma-node camera"

  # Busca semantica (via pgvector, para termos difusos)
  python3 retrieve_context.py --query "camera nao produz frames" --semantic

  # Listar dominios disponiveis
  python3 retrieve_context.py --domains

  # Navegar um diretorio especifico
  python3 retrieve_context.py --path "recamera/faults"

  # Limitar resultados
  python3 retrieve_context.py --query "pipeline" --max-results 5
"""
import sys, os, json, argparse, subprocess, re
from datetime import datetime

TREE_ROOT = os.path.expanduser('~/.hermes/tech_kb_tree')

def list_domains():
    """Lista dominios e subdiretorios disponiveis."""
    if not os.path.isdir(TREE_ROOT):
        print(f"Diretorio {TREE_ROOT} nao encontrado. Execute sync primeiro.")
        return

    print("=" * 60)
    print("  TECH KB TREE — DOMINIOS DISPONIVEIS")
    print("=" * 60)
    for d in sorted(os.listdir(TREE_ROOT)):
        dpath = os.path.join(TREE_ROOT, d)
        if not os.path.isdir(dpath) or d.startswith('.'):
            continue
        # Contar arquivos .md (exceto INDEX)
        md_files = [f for f in os.listdir(dpath) if f.endswith('.md') and f != 'INDEX.md']
        subdirs = [s for s in os.listdir(dpath) if os.path.isdir(os.path.join(dpath, s))]
        print(f"\n  {d}/  ({len(md_files)} entries, {len(subdirs)} subdiretorios)")
        for sd in sorted(subdirs)[:5]:
            sd_path = os.path.join(dpath, sd)
            sd_count = len([f for f in os.listdir(sd_path) if f.endswith('.md') and f != 'INDEX.md'])
            print(f"    └── {sd}/  ({sd_count})")
        if len(subdirs) > 5:
            print(f"    └── ... +{len(subdirs)-5} mais")

def navigate_path(rel_path):
    """Lista conteudo de um diretorio especifico."""
    target = os.path.join(TREE_ROOT, rel_path)
    if not os.path.isdir(target):
        # Tentar com .md
        target_file = target + '.md'
        if os.path.isfile(target_file):
            with open(target_file) as f:
                print(f.read())
            return
        print(f"Diretorio/arquivo nao encontrado: {rel_path}")
        return

    print(f"  {rel_path}/")
    entries = sorted([f for f in os.listdir(target) if f.endswith('.md') and f != 'INDEX.md'])
    subdirs = sorted([d for d in os.listdir(target) if os.path.isdir(os.path.join(target, d))])
    index_file = os.path.join(target, 'INDEX.md')

    if os.path.exists(index_file):
        with open(index_file) as f:
            content = f.read()
            # Mostrar only the header and subdirectories
            lines = content.split('\n')
            for line in lines:
                if line.startswith('#') or line.startswith('_') or line.startswith('- ['):
                    print(f"  {line}")

    print(f"\n  Subdiretorios: {len(subdirs)}")
    for sd in subdirs:
        sd_count = len([f for f in os.listdir(os.path.join(target, sd)) if f.endswith('.md') and f != 'INDEX.md'])
        print(f"    {sd}/  ({sd_count})")

    print(f"\n  Entradas: {len(entries)}")
    for e in entries[:20]:
        print(f"    {e}")
    if len(entries) > 20:
        print(f"    ... +{len(entries)-20} mais")

def search_text(query, max_results=10):
    """Busca textual com grep na arvore (multi-palavra)."""
    if not os.path.isdir(TREE_ROOT):
        print(f"Diretorio {TREE_ROOT} nao encontrado.")
        return

    # Split query em palavras e buscar cada uma (interseccao)
    words = [w for w in query.strip().split() if len(w) > 2]
    if not words:
        words = [query]

    matches = None
    for word in words:
        cmd = ['grep', '-ril', word, '--include=*.md', '--exclude=INDEX.md', TREE_ROOT]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        files = set(f for f in result.stdout.strip().split('\n') if f)
        if matches is None:
            matches = files
        else:
            matches &= files  # Interseccao: arquivos que tem TODAS as palavras

        if not matches:
            break

    if not matches:
        # Fallback: OR (qualquer palavra)
        print(f"(sem resultados com TODAS as palavras. Buscando qualquer uma...)")
        all_files = set()
        for word in words:
            cmd = ['grep', '-ril', word, '--include=*.md', '--exclude=INDEX.md', TREE_ROOT]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
            files = set(f for f in result.stdout.strip().split('\n') if f)
            all_files |= files
        matches = all_files

    if not matches:
        print(f"Nenhum resultado para '{query}'")
        return

    print(f"  {len(matches)} arquivo(s) encontrado(s):\n")
    for fpath in sorted(matches)[:max_results]:
        rel = os.path.relpath(fpath, TREE_ROOT)
        # Mostrar contexto
        for word in words[:3]:
            ctx_cmd = ['grep', '-i', '-n', '-C', '1', word, fpath, '--max-count=2']
            ctx = subprocess.run(ctx_cmd, capture_output=True, text=True, timeout=5)
            if ctx.stdout.strip():
                lines = ctx.stdout.strip().split('\n')
                print(f"  📄 {rel}")
                for line in lines[:4]:
                    print(f"     {line}")
                print()
                break
        else:
            print(f"  📄 {rel}\n")

def search_semantic(query, max_results=10):
    """Busca semantica via identity_db.py."""
    cmd = [
        sys.executable, os.path.expanduser('~/.hermes/scripts/identity_db.py'),
        'tech_kb', '--semantic', query
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    output = result.stdout.strip()
    if output:
        print(f"  Resultados semanticos para '{query}':\n")
        lines = output.split('\n')
        for line in lines[:max_results * 3]:  # ~3 lines per result
            print(f"  {line}")

def main():
    parser = argparse.ArgumentParser(description='Retrieval agent for tech_kb_tree')
    parser.add_argument('--query', '-q', type=str, help='Query de busca')
    parser.add_argument('--semantic', '-s', action='store_true', help='Usar busca semantica (pgvector)')
    parser.add_argument('--domains', '-d', action='store_true', help='Listar dominios')
    parser.add_argument('--path', '-p', type=str, help='Navegar diretorio especifico')
    parser.add_argument('--max-results', '-n', type=int, default=10, help='Maximo de resultados')
    args = parser.parse_args()

    if args.domains:
        list_domains()
    elif args.path:
        navigate_path(args.path)
    elif args.query:
        if args.semantic:
            search_semantic(args.query, args.max_results)
        else:
            search_text(args.query, args.max_results)
    else:
        # Padrao: listar dominios
        list_domains()

if __name__ == '__main__':
    main()
