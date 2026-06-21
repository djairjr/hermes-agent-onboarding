# Verificação de Integridade dos Embeddings

## Propósito
Scripts e protocolos para verificar se os embeddings locais estão íntegros e a busca semântica funciona corretamente. Executar após migrações, após Docker restart, ou quando desconfiar que os dados estão corrompidos.

## 1. Quick Check — Linha Única (todas as tabelas)

```bash
source ~/.hermes/hermes-agent/venv/bin/activate && \
PGPASSWORD=*** psql -h localhost -p 5433 -U postgres -d openbrain -c "
SELECT 'session_checkpoints' AS tabela, count(*) AS total, count(embedding) AS com_embedding FROM agent_identity.session_checkpoints
UNION ALL
SELECT 'identity_faults', count(*), count(embedding) FROM agent_identity.identity_faults
UNION ALL
SELECT 'agent_capabilities', count(*), count(embedding) FROM agent_identity.agent_capabilities
UNION ALL
SELECT 'identity_milestones', count(*), count(embedding) FROM agent_identity.identity_milestones
UNION ALL
SELECT 'identity_deliveries', count(*), count(embedding) FROM agent_identity.identity_deliveries
UNION ALL
SELECT 'tech_knowledge_base', count(*), count(embedding) FROM agent_identity.tech_knowledge_base;
"
```

Esperado: total == com_embedding para todas as tabelas (100%).  
Atual (04/06/2026): 391 registros, 391 embeddings.

## 2. Teste de Busca Semântica pt-BR

```bash
source ~/.hermes/hermes-agent/venv/bin/activate
python3 -c "
import os, sys; sys.path.insert(0, os.path.expanduser('~/.hermes/scripts'))
from identity_db import semantic_search

# Busca de exemplo — ReCamera (checkpoint mais recente)
r = semantic_search('session_checkpoints', 'ReCamera bridge python servidor web', limit=3)
for i in r:
    print(f'  sim={i[\"similarity\"]:.3f} | {i[\"display\"][:100]}')
"
```

**Baseline pt-BR (04/06/2026):**
- Query específica de projeto (ex: "ReCamera bridge python"): ~0.63-0.64
- Query conceitual (ex: "falha de identidade"): ~0.46-0.48
- Query genérica (ex: "embedding busca semântica"): ~0.32-0.57

Cair abaixo de 0.30 para query específica indica problema no modelo ou nos embeddings.

## 3. Teste de Similaridade — Pairwise Sanity

```bash
source ~/.hermes/hermes-agent/venv/bin/activate
python3 -c "
import os, sys; sys.path.insert(0, os.path.expanduser('~/.hermes/scripts'))
from identity_db import semantic_search, make_embedding

# Testar que a mesma entrada embedding + busca retorna ~1.0
import psycopg2
conn = psycopg2.connect(host='localhost', port=5433, user='postgres',
                        password='***PG_PASSWORD***', dbname='openbrain')
cur = conn.cursor()

# Pega o primeiro checkpoint com embedding
cur.execute('SELECT id, session_id FROM agent_identity.session_checkpoints WHERE embedding IS NOT NULL LIMIT 1')
row = cur.fetchone()
if row:
    emb = make_embedding(row[1])  # re-gera embedding do mesmo texto
    if emb:
        cur.execute('''
            SELECT id, 1 - (embedding <=> %s::vector)::float AS sim
            FROM agent_identity.session_checkpoints
            WHERE id = %s
        ''', (emb, row[0]))
        result = cur.fetchone()
        print(f'Sanity: auto-similarity do checkpoint {row[0][:8]} = {result[1]:.3f}')
        print(f'Esperado: ~0.85-1.0 (quanto maior, melhor)')
cur.close()
conn.close()
"
```

## 4. Verificação da Dimensão do Embedding

```bash
curl -s http://localhost:11434/api/embed -d '{"model":"nomic-embed-text-v2-moe","input":"test"}' | python3 -c "import json,sys; d=json.load(sys.stdin); print(f'{len(d[\"embeddings\"][0])}d')"
# Deve retornar: 768d

# Verificar se todas as tabelas estão consistentes com vector(768):
PGPASSWORD=*** psql -h localhost -p 5433 -U postgres -d openbrain -c "
SELECT table_name, data_type, character_maximum_length, udt_name
FROM information_schema.columns
WHERE table_schema='agent_identity' AND column_name='embedding';
"
```

## Quando Executar

1. **Após Docker restart** — verificar se o volume persistiu (`open-brain_postgres_data`)
2. **Após nova migração** — confirmar que novas entries têm embedding
3. **Mensalmente** — auditoria de integridade
4. **Quando busca semântica parecer fraca** — verificar se modelo mudou (Ollama update)