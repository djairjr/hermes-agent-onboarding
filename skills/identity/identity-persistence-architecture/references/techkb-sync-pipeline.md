# Tech KB Sync Pipeline (WSL → Radxa, 04/06/2026)

## Architecture

```
WSL (pgvector local)        Radxa (openclaw)
    │                           │
    │  source of truth          │  backup/replica
    │  254 entries              │  254 entries
    │  embedding vector(768)    │  (sem embedding)
    │  HNSW index               │
    │                           │
    └──── sync_techkb_push ────→│  (cada 6h, cron Hermes)
         (a cada 6h)            │
                                │  sync_supabase_radxa.py
                                │  NÃO inclui mais tech_knowledge_base
```

## Scripts

### Push (WSL) — `~/.hermes/scripts/sync_techkb_push.py`

Pipeline:
1. Exporta 254 entries do pgvector local para JSON (sem embedding)
2. SCP para Radxa: `/tmp/techkb_radxa.json`
3. Executa `sync_techkb_radxa.py` no Radxa
4. Verifica count via `docker exec psql`

```bash
# Executar manualmente:
source ~/.hermes/hermes-agent/venv/bin/activate
python3 ~/.hermes/scripts/sync_techkb_push.py

# Output esperado:
# Radxa online: radxa
# Radxa antes: 254 entries
# WSL local: 254 entries
# JSON salvo: /tmp/techkb_radxa.json
# SCP OK
# Executando sync_techkb_radxa.py no Radxa...
# Radxa depois: 254 entries (+0)
# VERIFICADO: Radxa = WSL
# === Push finalizado ===
```

### Ingest (Radxa) — `/home/radxa/scripts/sync_techkb_radxa.py`

- Lê `/tmp/techkb_radxa.json`
- Conecta PostgreSQL via psycopg2
  - host=localhost, port=5433, user=postgres, password=***PG_PASSWORD***
  - Obs: Docker mapeia host:5433 → container:5432
- Upsert com parameterized queries (escaping seguro)
- Log: `/home/radxa/logs/sync_techkb_radxa.log`

## Cron

- **Scheduler:** Hermes (job `e5a7eb23ad4a`)
- **Schedule:** `0 */6 * * *` (0:00, 6:00, 12:00, 18:00)
- **Tipo:** LLM-driven (roda sync_techkb_push.py)
- **Nota:** Se o cron falhar (WSL desligada), o próximo tick tenta de novo.
  O Radxa mantém a última versão bem-sucedida.

## Verificação

```bash
# Verificar log remoto:
ssh radxa@***RADXA_IP*** "tail -5 /home/radxa/logs/sync_techkb_radxa.log"

# Verificar count remoto:
ssh radxa@***RADXA_IP*** \
  "docker exec openbrain-postgres psql -U postgres -d openbrain -t -A -c \
  'SELECT count(*) FROM tech_knowledge_base'"

# Verificar count local:
python3 ~/.hermes/scripts/techkb_db.py count
```

## Remoção do sync Supabase (Radxa)

No `/home/radxa/scripts/sync_supabase_radxa.py`, a linha 53 foi comentada:
```python
# "tech_knowledge_base",  # REMOVIDO 04/06/2026 — WSL empurra direto
```

As outras ~45 tabelas continuam syncando Supabase → Radxa a cada 6h via cron
nativo do sistema. tech_kb é o único fluxo reverso (WSL → Radxa).

## Pitfalls

### 1. verify_count com quoting aninhado

O `verify_count()` original usava `psycopg2` via SSH inline com quoting
aninhado — falhava sempre (retornava -1). A correção foi usar `docker exec`
com comando simples:

```python
ssh('docker exec openbrain-postgres psql -U postgres -d openbrain -t -A -c "SELECT count(*) FROM tech_knowledge_base"')
```

### 2. Duplicatas pós-migração

O Radxa tinha 11 entries duplicadas (mesmo conteúdo, IDs diferentes) —
resíduo de migrações OB1 antigas (thoughts → tech_kb que gerou UUIDs
diferentes no Radxa vs WSL). Foram deletadas em 04/06/2026.

**Sintoma:** push reporta "ATENCAO: WSL=N Radxa=N+11".
**Correção manual:** `DELETE FROM tech_knowledge_base WHERE id IN ('uuid1','uuid2',...)`
após confirmar que o conteúdo já existe com o ID correto.

### 3. SCP falha silenciosa se arquivo muito grande

O JSON de 254 entries tem ~450KB. Se crescer demais (entries com content
JSONB muito grande), o SCP pode falhar. Monitorar: se o log do Radxa
mostrar "JSON carregado: 0 entries", o SCP pode ter corrompido o arquivo.
