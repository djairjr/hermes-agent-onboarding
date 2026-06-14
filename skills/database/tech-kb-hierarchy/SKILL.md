---
name: tech-kb-hierarchy
description: 'Manage the navigable tech_knowledge_base hierarchy: filesystem mirror + parent_id in pgvector. Inspired by HORMA (arXiv 2606.11680). Critical rule: category ambiguity always reported to the user.'
---

# Tech KB Hierarchy

## ⚠️ REGRA FUNDAMENTAL — Ambiguidade de Categorização

**NUNCA** decidir sozinho para onde uma entry ambígua deve ir.

Quando o mapeamento automático não é óbvio:

1. Identifique as opções possíveis (máx. 3)
2. Apresente cada opção com justificativa curta
3. A decisão final é do usuário

**Isso foi corrigido por Djair em 14/06/2026.** A tendência do agente é classificar agressivamente e reduzir o relatório. O oposto é o esperado: relatar a ambiguidade, não resolvê-la.

## Estrutura

Banco pgvector (`agent_identity.tech_knowledge_base`) + filesystem mirror em `~/.hermes/tech_kb_tree/`.

Colunas adicionadas na migração (14/06/2026):
- `parent_id` UUID self-referencing FK
- `path` TEXT — caminho relativo no filesystem mirror

## Domínios da Árvore

```
recamera/                   63  ReCamera SG200X: pipeline, overlayfs, sscma-node
embedded/puzzles/           74  puzzle algorithms: SimonSays, Mastermind, BallMaze
embedded/puzzles/timer-nicolau/  23  Timer-Nicolau, BombTimer
embedded/pitfalls/          11  cardputer, arduino, i2s
embedded/                   15  firmware, toolchain, Orange Pi
hermes-agent/patterns/      33  tool patterns (vision_analyze, cronjob...)
hermes-agent/spec/          15  architecture decisions
hermes-agent/pitfalls/      10  deepseek-tui, sqlite
hermes-agent/protocols/      3  discovery, identity_db, sync
hermes-agent/               11  config, plugins, curator
identity/discoveries/       18  AGENTS.md, contexto, descobertas
identity/benchmarks/         6  benchmarks
identity/                    6  meta, workflow, faults
supabase/                   10  OB1, MCP Supabase
general/pitfalls/           21  regras, timeout, pitfalls gerais
general/rules/               4  regras permanentes do usuario
general/                    10  contacts, procedimentos, orcamentos
infra/                       8  HA, Ollama, Radxa
art/                         2  Sylvia Sanchez
research/                    6  papers, game-design, psychology
```

## Navegação

```bash
ls ~/.hermes/tech_kb_tree/
cat ~/.hermes/tech_kb_tree/recamera/INDEX.md
grep -r "sscma-node" ~/.hermes/tech_kb_tree/ --include="*.md"
python3 ~/.hermes/scripts/identity_db.py tech_kb --semantic "camera nao produz frames"
```

## Sync Script

Local: `~/.hermes/scripts/sync_tech_kb_tree.py`.

```bash
# Dry-run primeiro — SEMPRE
python3 ~/.hermes/scripts/sync_tech_kb_tree.py --all --dry-run

# Modo completo
python3 ~/.hermes/scripts/sync_tech_kb_tree.py --all

# Modos individuais
python3 ~/.hermes/scripts/sync_tech_kb_tree.py --sync-fs        # banco -> fs
python3 ~/.hermes/scripts/sync_tech_kb_tree.py --update-paths   # path no pgvector
python3 ~/.hermes/scripts/sync_tech_kb_tree.py --update-parents # parent_id no pgvector
```

O script usa **splitting rules** (listas de regex no topo do arquivo) para desambiguar as categorias `reference` (129 entries) e `pitfall` (58 entries) por palavra-chave no nome + tags.

## Inserir entry com hierarquia

```bash
python3 ~/.hermes/scripts/identity_db.py insert-tech-kb '{
  "name": "Titulo",
  "category": "reference",
  "tags": ["tag1", "tag2"],
  "path": "recamera/faults/meu-arquivo.md",
  "content": {"synthesis": "Resumo..."}
}'
```

Se `path` for especificado, o sync respeita. Se vazio, infere por categoria + splitting rules.

## Pitfalls

- **Sempre dry-run antes de --all** para verificar o mapeamento
- **Ambiguidade = relatório, não decisão.** Se rules não cobrem uma entry, mostre as opções ao usuário
- Path manual no insert tem prioridade sobre inferência automática
- `--update-parents` cria entries "diretorio" virtuais no pgvector (category='directory')
- Nao deletar arquivos .md do fs sem remover a entry do banco
- Sempre rodar sync apos insert-tech-kb para manter fs mirror atualizado
