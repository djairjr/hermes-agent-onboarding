---
name: tech-kb-retrieve
description: 'Retrieval agent for tech_kb_tree — text search, semantic search, and hierarchy navigation. Inspired by HORMA (arXiv 2606.11680).'
---

# Tech KB Retrieve Agent

Agente especializado em navegar a hierarquia do tech_knowledge_base (mirror filesystem em `~/.hermes/tech_kb_tree/`).

## Uso direto (via terminal)

```bash
# Listar dominios disponiveis
python3 ~/.hermes/scripts/retrieve_context.py --domains

# Navegar diretorio especifico
python3 ~/.hermes/scripts/retrieve_context.py --path "recamera/faults"

# Busca textual multi-palavra (interseccao AND, fallback OR)
python3 ~/.hermes/scripts/retrieve_context.py -q "sscma-node camera"

# Busca semantica (pgvector, para termos difusos)
python3 ~/.hermes/scripts/retrieve_context.py -q "camera nao produz frames" --semantic
```

## Uso como subagente (delegate_task)

Quando precisar buscar contexto especializado:
1. Delegar com ferramentas `["terminal", "file"]`
2. Passar a query e o diretorio alvo
3. O subagente retorna os trechos relevantes

## Fluxo recomendado

Antes de responder qualquer pergunta do usuario sobre um topico ja visitado:

1. `retrieve_context.py -q "<termos do topico>"` para buscar na arvore
2. Se resultado vazio: `identity_db.py tech_kb --semantic "<termos>"`
3. Se ainda vazio: `session_search("<termos>")`

## Provenance tracking

Toda entry em tech_kb pode ter `session_ids` vinculando ao FTS5 do lcm.db.
Para ver estatisticas:
```bash
python3 ~/.hermes/scripts/link_session_provenance.py --show
```

Para backfill em entries orfas:
```bash
python3 ~/.hermes/scripts/link_session_provenance.py --backfill
```

## Contrastive skill discovery

```bash
# Relatorio de cobertura
python3 ~/.hermes/scripts/contrastive_skill_discovery.py --report

# Deteccao de gaps
python3 ~/.hermes/scripts/contrastive_skill_discovery.py --gaps

# Sugestoes de consolidacao
python3 ~/.hermes/scripts/contrastive_skill_discovery.py --consolidate
```

## Pitfalls

- Busca textual usa grep com AND entre palavras. Para OR, a query faz fallback automatico
- Stubs contem ate 800 chars de descricao — para conteudo completo, usar `identity_db.py tech_kb_get <UUID>`
- Apos `insert-tech-kb`, executar `sync_tech_kb_tree.py --sync-fs` para atualizar a arvore
