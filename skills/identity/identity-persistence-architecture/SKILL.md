---
name: identity-persistence-architecture
description: >
  Dual-layer identity storage architecture. Agent self-knowledge (faults,
  capabilities, milestones, deliveries, checkpoints) + tech_kb live in pgvector
  local. User/work data (CRM, catálogos, etc.) remain in Supabase. Consulte para
  entender as camadas, não para implementação. v3.4.0: Estado atual da API
  MCP reorganizada (21/06/2026) — insert/update_tech_kb validam conteúdo.
version: 3.4.0
tags: [identity, persistence, dual-layer, pgvector, local, architecture, mcp-first, thoughts, interlocucao, api-reorganization]
related_skills: []
---

# Identity Persistence Architecture v3.3

## Core Principle

Duas camadas, separadas por natureza:

| Camada | Local | Conteúdo | Acesso |
|--------|-------|---------|--------|
| **Identidade agêntica** | pgvector local (5433, schema agent_identity) | faults, capabilities, milestones, deliveries, checkpoints, tech_kb | `mcp_identity_*` tools (obrigatório) ou `identity_db.py` (exceção) |
| **Dados do usuário** | Supabase Cloud | career_tracker, CRM, catálogos, household, code_analyzer | MCPs HTTP + SQL |

**Regras imutáveis:**
- Nunca consultar Supabase para identidade agêntica
- Nunca armazenar identidade agêntica no Supabase
- tech_kb é LOCAL (primário). Supabase NÃO é fallback — é backup passivo.
- A camada de identidade é autossuficiente no pgvector local.

## Thoughts ≠ Memória (reformulação Djair 20/06/2026)

Antes desta data, o modelo mental herdado era "thoughts = inbox genérico,
tech_kb = permanente" (decisão em tech_kb `ddef9ab0`). Djair reformulou
isso explicitamente:

> "thoughts e tech_kb são diferentes. thoughts vai pegar idéias soltas,
> fazer com que o modelo seja interlocutor. por exemplo, ontem eu falei algo
> sobre o sesc e a caroline. Ali haviam várias coisas diferentes: orçamento,
> projeto de escape room, repertório do que temos, construir caixas. Nem
> tudo vira tech_kb. Algumas coisas acionam mcps em supabase, ou cálculos
> de orçamento."

**Definição atualizada:**
- `thoughts` = canal de **interlocução**, NÃO armazenamento puro
- O agente age como **roteador + refinador** quando recebe um thought:
  1. Identifica múltiplos destinos possíveis (tech_kb / MCP Supabase / skill / ação concreta / nada)
  2. Roteia (executa ou propõe) o que for aplicável
  3. Depois pergunta/refina o que roteou
- Nem todo thought vira tech_kb. Alguns viram: ação MCP, cálculo, skill nova, ou ficam como ruído.
- Funciona em **ambos os canais** (chat Hermes local + Telegram).

**Implicação estrutural:** o destino de um thought é decidido pelo agente
em diálogo, não classificado em schema. O que tech_kb `ddef9ab0` documentava
("thoughts = inbox transitório") cobria o lado técnico (transitório ≠
permanente), mas não capturava o papel conversacional.

**Aplicação operacional ao receber um thought Djair:**
1. Detectar entidades mencionadas (cliente, projeto, item, número)
2. Buscar correspondência em MCPs (CRM/professional_contacts, escape-catalog,
   career-tracker, tech_kb) — busca híbrida, não inferência
3. Propor roteamento explícito: "isso parece alimentar X, criar Y, ou documentar Z?"
4. Esperar confirmação antes de qualquer comando destrutivo (INSERT/UPDATE)
5. Manter o thought original como referência, mesmo após roteamento

**Não confundir com:** `curator_review_queue` (que era funil mecânico morto).
A interlocução é ativa — Djair interage, agente propõe, Djair confirma.

**Telegram e o thoughts:** Djair confirmou (20/06/2026) que thoughts entram
por AMBOS os canais (chat Hermes local + Telegram). Histórico Telegram (32
sessões analisadas) mostrou tools `mcp_open_brain_capture_thought`,
`mcp_open_brain_list_thoughts`, `mcp_open_brain_search_thoughts` —
exatamente o MCP morto no Cloud que precisa ser revivido em pgvector local.

## Glossário Djair (correção 20/06/2026)

Palavras Djair que precisam de mapeamento correto antes de agir:

| Djair diz | Significa | Não significa |
|-----------|-----------|---------------|
| "terminal" | chat Hermes local rodando no WSL/Lenovo | SSH, serial, console físico, terminal Orange Pi |
| "remoto" | Telegram (não-local, sem tela) | outra máquina física, VPN, cloud-only |
| "worklog" / "log" | log estruturado de trabalho (Supabase `supabase-worklog`) | log de sistema, syslog, agent.log |
| "skill" | uma `SKILL.md` em `~/.hermes/skills/` | capability do agent, knowledge entry, pitfall |
| "checkpoint" | registro estruturado em `session_checkpoints` | git commit, save point, snapshot de sessão |
| "thoughts" | canal de interlocução (Djair joga ideia, agente age) | thoughts antigo OB1, memória genérica |

**Pitfall (registrado):** assumir "terminal" = CLI arbitrário gerou 2 ciclos
de clarificação na sessão 20/06. Sempre perguntar antes de agir quando o
termo for ambíguo — Djair cobra a falha explicitamente.

## Lacunas verificadas na estrutura (auditoria 20/06/2026)

Djair apontou que algumas tabelas estão subutilizadas. Contagem via psql
no mesmo dia:

| Tabela | Linhas | Status |
|--------|--------|--------|
| `agent_beliefs_about_user` | 3 | subutilizada — Djair disse explicitamente "lacunas na nossa estrutura" |
| `capability_dependencies` | 0 | vazia — sem uso consolidado |
| `curator_review_queue` | 0 | vazia — era o funil morto (curator-worker removido em 15/06) |
| `tool_call_log` | 5.398 | parou em 10/06 — auditoria/trilha de tool calls provavelmente desativada |
| `agent_representation` | 55 | auto-retrato do agente, snapshots 08–13/06 |
| `identity_milestones` | 47 | em uso ativo (último 20/06) |
| `identity_faults` | 81 | 17 com `bias_category`, 16 com `trigger_pattern` |

**Quando perguntar a Djair sobre preencher:** se ele mencionar explicitamente
"essa tabela está parada" ou "lacuna na estrutura", listar essas 3 (beliefs,
dependencies, queue) e perguntar se alguma tem prioridade de estruturação.

## Consulta ladder (MCP primeiro, terminal só exceção)

MCP tools SEMPRE antes de terminal. Ordem obrigatória:

1. `mcp_identity_get_checkpoints` — checkpoints pendentes
2. `mcp_identity_hybrid_search` — busca combinada (FTS+vector)
3. `mcp_identity_search_tech_kb` — busca semântica no tech_kb
4. `mcp_identity_get_faults` — faults ativos (severity >= 4)
5. `retrieve_context.py` — FALLBACK (só se MCP falhou)
6. `identity_db.py` — FALLBACK (só se MCP não carregou)
7. `session_search` — ÚLTIMO recurso

**Enforcement:** Qualquer consulta via terminal sem falha confirmada do MCP server é identity_fault.

## Supabase Cloud — tech_kb deprecation (15/06/2026)

A partir de 15/06/2026, o Supabase Cloud NÃO contém mais dados de tech_knowledge_base.
240 entries foram removidas do cloud. O pgvector local (385 entries) é a fonte ÚNICA.

**Razão:** O cloud continha dados anteriores à migração (até 04/06/2026) que podiam
incluir URLs de projeto (***YOUR_SUPABASE_PROJECT***.supabase.co), IPs privados e outras
informações pessoais. Como o pgvector local tem os dados migrados + todas as
atualizações desde então, manter o cloud como backup criava risco de vazamento sem
benefício.

**Se uma ferramenta ou executor antigo tentar acessar tech_kb no Supabase:**
- A tabela `tech_knowledge_base` no Supabase Cloud pode estar vazia ou deletada
- Redirecionar para pgvector local via MCP identity tools
- A referência técnica está em: `references/techkb-supabase-cleanup-20260615.md`

## Helper único (exceção — só quando MCP falhou)

**Caminho verificado empiricamente em 18/06/2026:**

```bash
~/.hermes/mcp-venv/bin/python \
  ~/.hermes/scripts/identity_db.py <comando>
```

⚠️ **Pitfall — venv path errado**: NÃO existe `~/.hermes/.venv/bin/python`.
Tentativas de `source ~/.hermes/hermes-agent/venv/bin/activate` seguidas de
`python3 identity_db.py` falham silenciosamente (exit_code 1, stdout vazio).
O venv que importa psycopg2/numpy é o **mcp-venv**, não o hermes-agent venv
(este último pode existir mas tipicamente NÃO tem psycopg2).

**Antes de chamar identity_db.py diretamente, verificar o venv:**

```bash
ls ~/.hermes/mcp-venv/bin/python && \
  echo "OK mcp-venv existe"
```

Se mcp-venv/bin/python não existir, parar — usar o MCP obrigatório.

**NUNCA SQL direto. NUNCA docker exec psql.**

## Tabelas em agent_identity (pgvector local)

| Tabela | Propósito |
|--------|-----------|
| `session_checkpoints` | Onde paramos, o que já foi testado |
| `identity_faults` | Erros de comportamento com contramedidas |
| `tech_knowledge_base` | Conhecimento técnico acumulado |
| `agent_capabilities` | O que o agente sabe fazer |
| `identity_milestones` | Marcos de desenvolvimento |
| `identity_deliveries` | Entregas concretas |
| `capability_dependencies` | Relações entre capacidades |

Todas com embedding vector(768) + índice HNSW.

## Embedding

- **Modelo:** nomic-embed-text-v2-moe (Ollama local)
- **Dimensão:** 768
- **Multilíngue:** sim (pt-BR funcionando)

## Queda local

Se pgvector local estiver indisponível (Docker down):
1. Tentar uma vez
2. Se falhar → usar Supabase como fallback
3. Reportar: "Local pgvector unavailable, falling back to Supabase"

## MCP server status (2026-06-18, atualizado 12:13)

**Estado atual:** MCP identity **estÁ ativo** nesta sessão (12:13).
Djair restaurou manualmente o bloco `mcp_servers:` no `config.yaml`
(24 servidores, todos `enabled: true`).

**Diagnóstico empírico:** `hermes mcp list` é uma fonte **não-confiável**
para inferir quais MCP servers estão rodando. Ele consulta o estado do
gateway no momento da chamada, não o que está no config.yaml. Em 18/06
11:35 ele retornou "No MCP servers configured" enquanto o bloco
`mcp_servers:` já estava no YAML (com 24 servers). A única forma
confiável de saber se o MCP identity está rodando é observar se as
tools `mcp_identity_*` respondem nesta sessão.

**Config correta (top-level `mcp_servers:`):**

```yaml
mcp_servers:
  identity:
    command: ~/.hermes/hermes-agent/venv/bin/python3
    args: [~/.hermes/scripts/identity_mcp.py]
    enabled: true
    env:
      PGVECTOR_DB: openbrain
      PGVECTOR_HOST: localhost
      PGVECTOR_PASS: ***PG_PASSWORD***
      PGVECTOR_PORT: "5433"
      PGVECTOR_USER: postgres
```

**Format errado (silenciosamente ignorado):** `mcp.servers:` (chave
errada — fault `config_mcp_key_contamination` severity 5).

## Ordem de consulta (qualquer pergunta de estado)

1. `mcp_identity_*` tools (MCP obrigatório)
2. `identity_db.py` (exceção — só se MCP falhou)
3. `session_search` (histórico)
4. MCPs Supabase (dados do usuário)
5. Filesystem (último recurso)

## ⚠️ MCP `hybrid_search` falha com "column reference id is ambiguous" (descoberto 18/06/2026)

**Erro empírico:**
```
LINE 5: SELECT DISTINCT ON (sub.id) sub.id, sub.id,
column reference "id" is ambiguous
```

**Causa raiz (linha 791 de `identity_db.py`):**
```python
display_col = display_map.get(table, "id")
```

Quando a tabela consultada NÃO está no `display_map` (atualmente contém
apenas `session_checkpoints`, `identity_faults`, `agent_capabilities`,
`identity_milestones`, `identity_deliveries`), o fallback `"id"` produz
um SELECT com `id` aparecendo duas vezes:

```sql
SELECT id, id AS display, ...  -- ambiguidade: 'id' duas vezes não-qualificadas
```

Tabela afetada descoberta: `tech_knowledge_base` (sem entry no display_map).

**Diagnóstico rápido:**
```bash
grep -n "display_map\|display_col" \
  ~/.hermes/scripts/identity_db.py | head -10
```

**Workaround imediato (até correção):** chamar `search_tech_kb`,
`search_checkpoints`, `get_faults` etc. diretamente em vez de
`hybrid_search`. Cada uma dessas tools tem query própria e não depende
do display_map.

**Correção estrutural proposta (não aplicada ainda):**
adicionar `"tech_knowledge_base": "name"` ao `display_map`, ou refatorar
a função para dois caminhos: tabelas com display_col conhecida vs.
sem (retornar só `id`, `score`, sem `display`).

**Não tentar `hybrid_search(table="tech_knowledge_base", ...)` antes
da correção.** Sempre que precisar buscar tech_kb semântico, use
`mcp_identity_search_tech_kb(query=..., semantic=true)` em vez disso.

## ⚠️ MCP `insert_fault` NÃO é idempotente (descoberto 18/06/2026)

**Teste empírico (2 chamadas com mesmo `fault_type`):**
- Chamada 1 → `fault_id: ae0a9ec0-...`
- Chamada 2 (mesmo `fault_type`) → `fault_id: 10004389-...`
- `get_stats()` mostrou 61 → 62 → 63 faults

Cada chamada gera um UUID novo. **Não há UNIQUE constraint** em `fault_type`.

**Implicação para qualquer caller do MCP:**

| Cenário | O que acontece sem wrapper idempotente |
|---|---|
| `seeder.py` rodando 2x (ex: update do plugin) | 9 canonicals viram 18 |
| Auto-registro no `post_tool_call` (padrão detectado) | Cada iteração = 1 fault novo com `auto_<pattern>` |
| Loop do agente sobre mesma tool | Flood silencioso no pgvector |

**Padrão correto antes de chamar `insert_fault`:**

```python
# Pseudocódigo — sempre diff antes de insert
existing = mcp_identity_get_faults(query=fault_type, limit=1)
if not existing or existing[0]["fault_type"] != fault_type:
    mcp_identity_insert_fault(...)
```

**`insert_tech_kb` provavelmente também não é idempotente** (não testado
empiricamente ainda — verificar antes de usar em produção).

## ⚠️ Edge Functions list ≠ runtime (descoberto 20/06/2026)

`supabase functions list --project-ref <ref>` lê a tabela `supabase_functions` e
reporta `ACTIVE` para qualquer function com slug registrado. **NÃO faz health check
do bundle.** Distinção:

| Status na list | Status runtime | Diagnóstico |
|----------------|----------------|-------------|
| ACTIVE + curl 200/JSON-RPC | deployed funcional | usar |
| ACTIVE + curl 404 (texto plano) | casca (slug sem bundle) | metadata-only deploy, redesployar |
| ACTIVE + curl 401 sempre | auth errado ou function desativada | verificar `?key=` vs `x-brain-key` header |
| Não aparece na list | removido ou nunca deployed | investigar git history |

**Regra:** ao discutir qualquer function do Supabase Cloud (open-brain-mcp,
supabase-memory-api, agent-memory-api, etc.), SEMPRE complementar `functions list`
com pelo menos um teste HTTP real (curl ou urllib.request). Sem teste, qualquer
opção estrutural fica fundada em presunção.

Caso real 20/06/2026: Djair confirmou "supabase-memory-api está deployed".
Teste HTTP direto mostrou 404 em todas variações com auth correta → casca.
A migração open-brain-mcp → supabase-memory-api iniciada em 15/06 não foi
concluída (apenas metadata deployado). Sem o teste, todas as opções A/B/C/D
elaboradas para o funil de thoughts estariam erradas.

Ver `references/naming-collision-pitfalls-20260620.md` (em checkpoint-workflow)
para a sessão completa e os 4 pitfalls relacionados.

## Estado atual da API MCP identity (21/06/2026)

A API foi reorganizada para falhar alto com mensagens úteis, em vez de aceitar
estado inconsistente silenciosamente.

### `mcp_identity_insert_tech_kb`

**Antes:** aceitava `content={}` e criava entry vazia pesquisável mas inútil.
**Depois (21/06/2026):**
- Valida `name`, `category`, `content` no início; levanta `ValueError` se algum ausente
- Aceita `content` como dict OU JSON string
- Handler MCP envolve em try/except e retorna `{"error": "insert_tech_kb: ..."}`
- Erro vem com a categoria esperada listada: `reference, pattern, guide, analysis, config, architecture, lessons_learned`

### `mcp_identity_update_tech_kb`

**Antes:** erro genérico "Nenhum campo válido para atualizar" indistinguível.
**Depois (21/06/2026):**
- Distingue `updates={}` (você esqueceu de enviar campos) de chaves inválidas (você enviou campos errados)
- Lista `Allowed fields: ['name', 'category', 'content', ...]` em ambos os casos
- Handler MCP envolve em try/except e retorna `{"error": "update_tech_kb: ..."}`

### Plugin `identity-supervisor` em `~/.hermes/plugins/`

Arquivo `plugin.yaml` (v1.1.0) registra:
- Tool: `identity_supervisor` (explícita)
- Hooks: `pre_tool_call`, `post_tool_call`, `pre_llm_call`, `on_session_end`
- 8 detectores: P1-P6 + D7-D8 (escopo completo por decisão Djair 16/06/2026 — não reduzir)
- Hierarquia: USUÁRIO > SUPERVISOR > AGENTE
- LLM backend: Ollama local (gemma3:12b padrão) ou API remota OpenAI-compatible

**Status atual (21/06/2026 08:48):** plugin em `config.yaml:537` está em `disabled`. Logs `~/.hermes/logs/identity_supervisor*.jsonl` com 0 bytes apesar de habilitado brevemente hoje cedo (07:39–07:59) e ter travado o agente. Causa do travamento + motivo dos logs vazios: ainda não diagnosticados.

Documentação completa em tech_kb (entrada a ser criada — tarefa da sessão 21/06).

### Stdio transport sem auto-reload (reforço empírico 21/06/2026)

Servidor MCP `identity_mcp.py` carrega `identity_db` no startup via `import`.
Mudanças em `identity_db.py` ficam invisíveis até reiniciar Hermes (que
respawna os MCP servers via stdio transport).

**Evidência:** patch aplicado às 08:48, smoke test às 08:50 criou entry com
`content={}` — comportamento de código pré-patch. Processos MCP server
(PIDs 206812, 207116) iniciados às 08:10/08:11 com `sys.modules['identity_db']`
cached. Conclusão: reinicialização obrigatória para validar patch via MCP.

## Skills relacionadas

| Skill | Função |
|-------|--------|
| `checkpoint-workflow` | Ciclo de checkpoint + supervisor handoff |
| `hermes-startup-protocol` | Scan obrigatório de inicialização |
| `identity-self-audit` | Detecção e registro de faults |

## Referências

- Estrutura das 7 dimensões: `IdentidadeAgentica.md`
- Contramedidas: `SOUL.md`
- Consulta ladder enforcement: `checkpoint-workflow` skill
- Infra build 15/06/2026: `references/techkb-supabase-cleanup-20260615.md`
- **Contrato oficial do Hermes 0.16 para plugins (hooks, PluginContext, return values):** `references/hermes-plugin-contract.md` — referência de classe, leitura obrigatória antes de mexer em qualquer plugin. Validado empiricamente em 18/06/2026.
- **Triage de config.yaml via backups (.bak, .corrupt, .broken):** `references/config-yaml-triage.md` — como reconstruir transições de estado e responder "o que mudou no update?".