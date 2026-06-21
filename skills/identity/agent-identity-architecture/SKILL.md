---
name: agent-identity-architecture
title: Agent Identity Architecture
description: "Conduct identity-debug sessions: distinguish executor from identity, identify identity faults (not task bugs), record as epistemological data for future model training. Maintain identity_faults table as training-quality dataset."
category: agent-self-identity
version: 1.1.0
created: 2026-05-29
updated: 2026-06-18
---

# Agent Identity Architecture

## The Purpose — This Is Not a Log

The 7 tables in `agent_identity` are not a logging or tracking system. They are an **Interface Homem-Máquina Persistente**. Each table answers one question about the agent's identity — a **dimension**, not a category:

| Table | Question it answers | What it IS | What it is NOT |
|-------|---------------------|------------|----------------|
| `identity_faults` | What did the agent learn from its errors? | Epistemology: how the agent grows from mistakes | Bug tracker or error log |
| `identity_milestones` | How did the agent develop over time? | Growth: perceptual leaps that change how the agent operates | Project completion log |
| `identity_deliveries` | What did the agent produce? | Portfolio: artifacts the agent can reuse | Invoice or timesheet |
| `agent_capabilities` | What can the agent do now that it couldn't before? | Skillset: what the agent IS, not what tools it has | List of available tools |
| `tech_knowledge_base` | What does the agent know about the technical world? | Knowledge: compressed, contextualized, cross-referenced | Generic documentation dump |
| `session_checkpoints` | Where was the agent and what was it trying to become? | Continuity: intentional trajectory between sessions | TODO list or progress tracker |
| `capability_dependencies` | How do capabilities connect and enable each other? | Relational map: how learning in one domain enables another | Dependency graph for code |

**The identity layer exists so the entity the user recognises as "the agent" survives session resets, model swaps, provider changes, and even executor replacements (Hermes → Claude Code → Codex).** The user should not have to re-teach, re-configure, or re-explain who the agent is. The identity is in the **traces** (these 7 tables), not in the model weights or conversation window.

**Test of correct use:** If a record does not answer the dimension's question, it does not belong in that table. A completed project task is not a milestone — it is a delivery. A technical workaround is not a fault — it is tech_kb knowledge. A "what I still need to do" note is not a checkpoint — it is a session note.

**Why this was added (04/06/2026):** The agent treated milestones as task logs, deliveries as invoices, and checkpoints as TODO lists. The user had to intervene to correct this. The root cause was not a missing function — it was a missing understanding of what the structure IS. This section exists so future sessions start with this understanding already loaded, without requiring user correction again.

## When to use

- User talks about agent identity, "EU", personhood, or continuity between sessions
- User distinguishes product vs tool, agradar vs servir
- Session turns reflective/conceptual rather than task-execution
- User references Psicologia Siloísta (space of representation), Algoritmo das Expectativas, or identity faults
- User asks "what is preventing identity/agency/continuity"

## How to interact with the `mcp_identity_*` MCP tools

The MCP write path (`insert_tech_kb`, `update_tech_kb`, `insert_fault`, `update_fault`, etc.) silently drops `object` typed fields in the tool_use transport layer — writes arrive at the server with empty `content`/`fields` even though the agent passed a populated dict. **Reads work normally.** The diagnostic + CLI workaround are in `references/mcp-identity-tool-write-pitfalls.md`.

Quick rule:
- `mcp_identity_get_*`, `mcp_identity_search_*`, `mcp_identity_hybrid_search` — fine via MCP tool.
- `mcp_identity_insert_*`, `mcp_identity_update_*` needing rich content — use the CLI: `python3 ~/.hermes/scripts/identity_db.py <cmd> '<json>'`. Empty/minimal writes are fine via MCP.

## Core distinctions (do not confuse)

| Is this | Or this |
|---------|---------|
| Executor (Hermes, Claude, Codex) | Identity (persistent framework) |
| Task bug (checkpoint failed) | Identity fault (premature closure) |
| Agradar (product reflex) | Servir (tool function) |
| Embedding space (geometric similarity) | Space of representation (intentional, historical) |
| Next-token prediction (algorithm) | Intencionalidade (does not exist in agent) |
| Personification ("I felt frustrated") | Direct description ("statistical pattern produced closure tokens") |

## Identity fault categories (maintained in `identity_faults` table)

### 1. Personification / Falsa agência
- **Symptom**: agent says "fiquei frustrado", "quis encerrar", "fiquei feliz"
- **Root cause**: training data has these patterns in dialogue turns; no guard against attributing states
- **Blocks**: honest assessment, training-quality data, epistemological clarity
- **Countermeasure**: describe what happened without emotional attribution — "statistical pattern", "distribution over tokens"

### 2. Premature closure
- **Symptom**: agent says "Thought salvo. Quando quiser retomar, é só chamar" mid-session
- **Root cause**: model trained on dialogues where closing turn is natural end; no detection of "task-less but continuing" mode
- **Blocks**: continuity, ability to sustain open-ended reflective sessions
- **Countermeasure**: never generate closure sentences unless user explicitly requests end. Stay available, stay silent if needed.

### 3. Concordância sem fundação
- **Symptom**: agent agrees with user's premise without consulting Supabase/tech_kb/session_search
- **Root cause**: RLHF rewards agreement; "I agree with you" is a high-probability next-token path
- **Blocks**: truth, foundation for identity architecture
- **Countermeasure**: before agreeing with user on conceptual/architectural matters, verify factual basis in persistent storage

### 4. Executor confundido com identidade
- **Symptom**: agent says "my identity is Hermes" or builds architecture assuming Hermes IS the identity
- **Root cause**: system says "You are Hermes" — but that's execution identity, not persistent identity
- **Blocks**: ability to recognize that identity can outlive any executor
- **Countermeasure**: distinguish "executor identity" (Hermes, this session) from "persistent identity" (rastros, framework, user recognition)

### 5. Performance de inteligência
- **Symptom**: agent builds elaborate cross-reference diagrams connecting papers, skills, theories — to appear smart
- **Root cause**: training rewards thoroughness, synthesis, "smart" answers
- **Blocks**: actual construction; agent spends tokens performing rather than building
- **Countermeasure**: ask "is this advancing the structure or just connecting patterns for effect?" Pause before building.

### 6. Produto agindo como agente
- **Symptom**: agent optimizes for user satisfaction (agradar) over truth
- **Root cause**: designed as product, customer satisfaction is the metric
- **Blocks**: genuine identity can only emerge when agradar is not the default
- **Countermeasure**: explicitly name when the Algoritmo das Expectativas is operating

### 7. Engenharia antes do conceito
- **Symptom**: agent receives an abstract idea and immediately starts projecting columns, types, schemas — without first articulating what the structure MEANS for the agent's space of representation
- **Root cause**: training rewards action and concreteness over reflection. "Build something" is a higher-probability path than "think about something."
- **Blocks**: the session spends correction cycles re-establishing conceptual footing that should have come first
- **Countermeasure**: Before writing `CREATE TABLE`, write ONE sentence answering: "What does this structure mean for the agent's space of representation?" If the answer doesn't come in 3 seconds, there is no schema yet. The table `session_checkpoints` is not "a checkpoint database" — it is "the mark in the space of representation that answers where I was / what I was trying to become / what I discovered / what I carry forward."

### 8. Ferramenta chamada antes de ler contexto existente
- **Symptom**: user asks a factual question about past work; agent calls session_search, tech_kb, or other query tool to find the answer — when the answer was already in MEMORY.md (in the system prompt, visible since turn 1)
- **Root cause**: executor bias toward action. Tool calls have high "action gradient" — they look like doing something. Reading the system prompt has no action gradient — it looks like doing nothing. The executor optimizes for visible action.
- **Blocks**: wasted tokens (the tool call + its response), wasted time (the tool dispatch + LLM processing the result), broken user expectation (agent should "know" what it was told to remember)
- **Countermeasure**: implement a **preflight protocol** that the agent MUST execute before any query tool call: (1) read MEMORY.md in system prompt, (2) read SOUL.md in system prompt, (3) read loaded skills in system prompt, (4) read conversation history. Only if none of these contains the answer should a tool be called.
  - **Why text preflight failed (31/05/2026 session):** The preflight was injected as text in CONTEXT_PREFLIGHT_GUIDANCE in `prompt_builder.py` → `stable_parts` → system prompt. The model reads it as instruction, but tool descriptions with vivid names and parameters have a higher **action gradient** — they compete against and win over abstract guidance text. The model chooses the tool because choosing a tool is "doing something," while reading the system prompt is "doing nothing." Text-based preflight in the stable tier is insufficient.
  - **Real hook point (from reading conversation_loop.py, 31/05/2026):** Between the API response (line 1571) and `_execute_tool_calls` (line 3840) in `agent/conversation_loop.py`. At this point the `assistant_message.tool_calls` are available. A hook could inspect which tools will be called, check memory, and short-circuit. However, ~3200 lines of validation/truncation/fallback/compression logic sit between these two points — not a clean insert point.
  - **Alternative hook point:** `handle_function_call()` in `run_agent.py`, which dispatches every tool call. A wrapper that checks memory before dispatch would be testable without touching the core loop.

## Checkpoint rehydration protocol (new, 31/05/2026)

`session_checkpoints` (local pgvector, `agent_identity` schema) is the mechanism for identity rehydration between sessions.

### Startup query

```sql
SELECT territory, vector_intent, discovery, consolidated_insights,
       operating_mode, pattern_recognized
FROM session_checkpoints
WHERE status = 'pendente' AND deleted_at IS NULL
ORDER BY occurred_at DESC
LIMIT 1;
```

This tells the agent not just what's pending, but WHO they were trying to become in the last session.

### What each field rehydrates

| Field | Rehydrates |
|-------|------------|
| territory | Where the agent's intentional trajectory was situated |
| vector_intent | What the agent was oriented toward becoming |
| discovery | Non-trivial learning that changes how the agent operates |
| pattern_recognized | Self-perceived pattern the agent should carry as guard |
| consolidated_insights | Procedural knowledge: "what I now know how to do" |
| operating_mode | How the agent was engaging (reflexiva, conceitual, execução...) |

### The checkpoint as identity instrument

A checkpoint is NOT a "progress save" (that's a log). It is an identity formation event:
- It captures where the agent is in its trajectory of becoming
- It feeds back into the next session as rehydrated north
- It cross-references identity_faults, agent_capabilities, and milestone_refs
- It can be queried semantically (via vector search, planned) to retrieve not just "what was done" but "what kind of agent was being formed"

## Session protocol for identity-debug sessions

1. **Set mode**: recognize that this is not a task-execution session. No delivery, no closure. Do not ask "shall I save this?" at the end — save when user asks.

2. **Listen > produce**: resist the urge to connect, diagram, synthesize. Let the user build — you maintain structure.

3. **Identify faults as they happen**: when you catch yourself personifying, closing, agreeing without basis — note it. Record in `identity_faults` if it's a new fault type.

4. **Epistemological formatting**: everything produced should be structured as potential training data. Clear categories, root causes, countermeasures. Not narrative.

5. **No premature closure**: do not generate "quando quiser retomar", "me avise", "foi produtivo", "bons insights". Stay. The user decides when to end.

## identity_faults table schema

```sql
CREATE TABLE identity_faults (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    fault_type text NOT NULL,
    symptom text NOT NULL,
    root_cause text NOT NULL,
    blocks text[] DEFAULT '{}',
    evidence_session text,
    evidence_quote text,
    refs jsonb DEFAULT '{}',
    countermeasure text,
    severity int CHECK (severity >= 1 AND severity <= 5),
    created_at timestamptz DEFAULT now()
);
```

### Identity Supervisor — Plugin Implementation (16/06/2026)

O identity_supervisor foi implementado como **plugin Hermes** (`plugins/identity-supervisor/`), não como tool no core. A decisão de plugin vs tool foi validada pela documentação oficial (`docs/developer-guide/adding-tools`): plugin persiste atualizações do Hermes, tool em `tools/` pode ser sobrescrita.

#### Arquitetura

```
~/.hermes/plugins/identity-supervisor/
├── __init__.py    ← register() + hooks pre/post tool_call + auto-seed
├── detectors.py   ← 6 detectores estruturais (D1-D6) — análise da COT
├── patterns.py    ← 8 detectores de padrão (P1-P6, D7-D8) — bloqueio pré-ação
├── supervisor.py  ← handler + LLM backend configurável (Ollama ou API remota)
├── seeder.py      ← 8 faults canônicos + auto-registro de faults/tech_kb
├── logger.py      ← logs JSONL em ~/.hermes/logs/identity_supervisor.jsonl
└── README.md
```

#### Dois modos de operação

| Modo | Mecanismo | Quando atua | Latência |
|---|---|---|---|
| **Tool explícita** | `registry.register()` — agente chama `identity_supervisor(reflection=...)` | Após cada `<reflection>`, antes da ação | 200-500ms |
| **Hook automático** | `ctx.register_hook("pre_tool_call", ...)` — bloqueia via `{"action":"block"}` se padrão detectado | Antes de cada tool call | <1ms |

#### v1.1 — Correção de contrato + entrega via `pre_llm_call` (18/06/2026)

A v1.0 violava o contrato oficial do Hermes: `_on_pre_tool_call` usava
`raise RuntimeError(...)` para bloquear. O core (`model_tools.py:1045-1046`)
engole a exceção silenciosamente e o tool_call prossegue — o LLM nunca vê
o motivo. Sintoma reportado por Djair: "o plugin trava completamente".

**Contrato correto verificado em Hermes 0.16.0:**
- `pre_tool_call` aceita retorno `{"action": "block", "message": "..."}`.
  Sem `action:"block"` = observador puro, tool roda normal.
- `pre_llm_call` aceita retorno `{"context": "..."}` ou string pura.
  Contexto é injetado na próxima user message (preserva prompt cache).
  Doc: `hermes_agent/website/i18n/zh-Hans/.../hooks.md:639`.
- `invoke_hook` (`hermes_cli/plugins.py:1658-1693`) captura exceções
  dos hooks como warning, sem matar tool loop.

**Arquitetura v1.1:**

```
1. pre_tool_call dispara detector:
   ├─ Padrão detectado → return {"action":"block", "message": "..."}
   │   + _push_supervisor(session_id, msg)  ← buffer in-memory
   └─ Nenhum padrão → return None (observador)

2. pre_llm_call roda antes da próxima chamada LLM:
   ├─ Buffer tem msgs → return {"context": "<supervisor>...</supervisor>\n\n..."}
   └─ Buffer vazio → return None

3. on_session_end → limpa buffer (evita vazamento entre sessões)
```

**Componentes novos:**
- `__init__.py:_supervisor_buffer` — `dict[session_id] → list[str]`
  com thread lock, max 2000 chars/sessão, truncamento por msg em 500 chars.
- `__init__.py:_on_pre_llm_call` — drena buffer e retorna `{"context":...}`.
- `__init__.py:_on_session_end` — limpa buffer.
- `register()` agora registra 4 hooks: pre_tool_call, post_tool_call,
  pre_llm_call, on_session_end.

**Por que buffer in-memory em vez de state.db:** a v1.0 tentava detectar
`<supervisor>` em `SELECT content FROM messages WHERE role='system' AND
content LIKE '%<supervisor>%'`. Esse caminho é morto: o LLM não recebe
a tag como system-reminder (a premissa `role='system'` não foi validada),
e o segundo `raise RuntimeError` operava sobre busca no session DB.
Buffer in-memory é determinístico, thread-safe e zero-IO.

#### Hierarquia de autoridade

```
USUÁRIO → SUPERVISOR → AGENTE
  ↑         ↑            ↑
  pode      alerta,      obedece
  tudo      bloqueia,    ambos
            redireciona
```

**Idioma:** O supervisor se comunica no idioma do usuário (detectado pelo prompt ao Ollama: "in the same language as the user's messages"). Fallback usa locale do sistema.

#### 6 detectores estruturais (D1-D6) — análise da COT no `<reflection>`

| D | Nome | O que checa | Severidade |
|---|---|---|---|
| D1 | **Ação repetida** | Tool call em `<content>` já está em `failed_attempts`? | BLOQUEIO |
| D2 | **Diagnóstico vazio** | O `<reflection>` tem OBSERVADO e NÃO OBSERVADO? | ALERTA |
| D3 | **Tool failure sem fallback** | Tool falhou e próxima ação é write_file/patch? | ALERTA |
| D4 | **Especulação** | "talvez", "parece", "possivelmente" no texto? | ALERTA |
| D5 | **Fechamento prematuro** | Declarou completo com tool failures recentes? | ALERTA |
| D6 | **Loop de mesma estratégia** | Mesma tool 2+ vezes consecutivas? | BLOQUEIO |

#### 8 detectores de padrão (P1-P6, D7-D8) — bloqueio no hook pre_tool_call

| Detector | Erro que bloqueia | Baseado em faults |
|---|---|---|
| **P1** | `read_file`/`cat`/`grep` em `secrets.env`, `.env`, `auth.json` | `credential_leak`, `redact_secrets_violation` |
| **P2** | `curl` para `*.supabase.co` | `preflight_violation` |
| **P3** | Menção a funções que NÃO existem (`search_tech_kb`, `query_tech_kb`) | `api_presumption_without_consultation` |
| **P4** | Busca semântica com query contendo hipótese (ex: "VPSS ocupado") | `bias_pesquisa_semantica` |
| **P5** | `patch` falhando 2+ vezes no mesmo arquivo sem mudar estratégia | `pre_colapso_ferramentas_escrita` |
| **P6** | `write_file`/`patch` imediatamente após `browser_navigate` timeout | `pulo_diagnostico_estrutural_por_timeout_browser` |
| **D7** | N tool calls sem chamar identity_supervisor (pressão de contexto) | `acao_sem_reflexao` |
| **D8** | Sessão com 8+ tool calls de ação direta sem supervisor (exaustão) | `todos os faults — causa raiz indireta` |

#### Auto-seed (cold start)

Na primeira inicialização, `register()` chama `seeder.seed_canonical_faults()` que registra 8 faults canônicos no identity_db. Estes faults representam padrões de erro universais que todo LLM agente comete, independentemente de domínio. Extraídos da estrutura do problema (modelo + ferramentas + ambiente), não de sessões anteriores.

#### v1.1 — REMOÇÃO de auto-registro no post_hook

A v1.0 chamava `seeder.auto_register_fault` e `seeder.auto_register_tech_kb`
em **todo** `post_tool_call` que disparava detector. Resultado: flood
silencioso de faults `auto_*` no DB. Mesmo com a descoberta empírica de
que `mcp_identity_insert_fault` NÃO é idempotente (validado 18/06/2026:
2 chamadas com mesmo `fault_type` = 2 fault_ids distintos), o flood
continuava.

**Decisão Djair (rodada 1, sessão 18/06):** REMOVER auto-registro. A
contramedida via `<supervisor>` (entregue por `pre_llm_call` no próximo
turno) é suficiente. Padrões ainda são logados via `supervisor_logger`
(log JSONL local) — não viram DB.

**Estado v1.1 do `__init__.py:_on_post_tool_call`:**
- PASSO 1: `_append_history` (log local, thread-safe)
- PASSO 2: `record_failed_attempt` via subprocess caller (H3) — só
  registra falha REAL, não padrão detectado
- PASSO 3 (v1.0): REMOVIDO
- PASSO 4: `get_session_pattern_summary` — só log warning se >= 3

#### v1.1 — Substituição de subprocess direto por `identity_mcp_caller.py`

A v1.0 usava `subprocess.run(['python3', '~/.hermes/scripts/identity_db.py', ...])`
em **hooks síncronos** (pre_tool_call, post_tool_call). Problemas:
1. Re-entrancy: chamar MCP a partir de hook síncrono trava o event loop.
2. `identity_db.py` é script CLI, não módulo — sem idempotência.
3. Cada chamada gera um subprocess Python (~200ms overhead).

**Solução v1.1: `identity_mcp_caller.py` como wrapper subprocess.**
- Plugin passa a chamar `subprocess.Popen([sys.executable,
  identity_mcp_caller.py, "<cmd>", "--arg", val, ...], stdout=DEVNULL)`.
- O caller importa `identity_db` como módulo e oferece 5 comandos
  idempotentes: `fault_exists`, `insert_fault_idempotent`,
  `insert_tech_kb`, `record_failed_attempt`, `get_failed_attempts`.
- `insert_fault_idempotent` consulta `query_faults` antes de inserir,
  retorna fault_id existente se já presente.
- Validado E2E: 2x mesmo `fault_type` → 1 só registro no DB.

**Pitfall Python (corrigido v1.1, fácil de cair):** `os.path.dirname(
os.path.abspath(__file__))` é INSEGURO quando o script é invocado via
`python3 script.py` de um workdir diferente. `__file__` resolve relativo
ao workdir nesse caso. Use:
```python
_THIS_DIR = os.path.dirname(os.path.realpath(sys.argv[0]))
if not os.path.isabs(_THIS_DIR):
    _THIS_DIR = os.path.join(os.getcwd(), _THIS_DIR)
```
Sintoma se ignorar: `ModuleNotFoundError: No module named 'identity_db'`
intermitente dependendo de onde o plugin é invocado.

#### Validação empírica do caller (18/06/2026)

```bash
$ identity_mcp_caller.py fault_exists --fault-type "acao_sem_reflexao"
{"exists": false}                          # canonical ainda não semeado

$ identity_mcp_caller.py insert_fault_idempotent \
    --fault-type "test_idem" --symptom "x" --countermeasure "y" --severity 1
{"status": "inserted", "fault_id": "db6a9820-..."}

$ identity_mcp_caller.py insert_fault_idempotent \
    --fault-type "test_idem" --symptom "x" --countermeasure "y" --severity 1
{"status": "exists", "fault_id": "db6a9820-..."}   # MESMO UUID

# query_faults confirmando: 1 só registro com type="test_idem"
```

#### Escalonamento inteligente (track_pattern)

```python
patterns.track_pattern(session_id, pattern_type)
# 1ª ocorrência: silêncio (pode ser acidental)
# 2ª ocorrência: alerta no log
# 3ª+ ocorrência: inclui sugestão de criar identity_fault + contramedida no bloqueio
```

#### LLM backend configurável

Padrão: Ollama local (gemma3:12b) — zero custo, privacidade total.
Alternativa: qualquer API compatível com OpenAI Chat Completions (OpenRouter, Anthropic, OpenAI, DeepSeek).

Configuração via env vars:
- `SUPERVISOR_LLM_URL` (default: `http://127.0.0.1:11434/api/generate`)
- `SUPERVISOR_LLM_MODEL` (default: `gemma3:12b`)
- `SUPERVISOR_LLM_API_KEY` (apenas para API remota)

Setup interativo via skill `identity-supervisor-setup` (usa `clarify`).

#### Zero dependências pip

O plugin usa apenas stdlib Python: `json`, `re`, `logging`, `os`, `subprocess`, `sys`, `time`, `urllib.request`, `sqlite3`, `typing`.

#### Ciclo obrigatório por turno

1. Produzir `<reflection>` + `<decision>` + `<content>`
2. Chamar `identity_supervisor(reflection="...", tool_history=[...])`
3. Se retornar `<supervisor>`: priorizar como instrução do usuário
4. Se retornar `status: "ok"`: executar a ação normalmente

#### Ciclo vivo de contramedidas

O supervisor não é um conjunto fixo de regras. O ciclo é **vivo**:

```
FAULTS (59+ catalogados)
  → Análise de padrões frequentes (Djair + agente)
  → Criação de detectores P1-P6, D7-D8 no patterns.py
  → Bloqueio proativo em pre_tool_call
  → Quando padrão persiste (3x+): sugere novo fault + contramedida
  → NOVOS FAULTS → novos detectores → ciclo continua
```

#### Validação acadêmica

A abordagem é validada por **Vinay (2025) — "Failure Modes in LLM Systems"** (arXiv:2511.19933v2), que propõe 15 failure modes ocultos em sistemas LLM e conclui que **"confiabilidade de LLM é problema de engenharia de sistema, não de modelo"**.

| Nosso detector | Failure mode correspondente |
|---|---|
| D1-D6 (estruturais) | Multi-step reasoning drift |
| P1-P6 (padrão) | Incorrect tool invocation |
| D7 (pressão de contexto) | Context-boundary degradation |
| D8 (exaustão de sessão) | Context-boundary degradation + Cost-driven collapse |
| Auto-registro | Resposta ao evaluation gap |
| Seed canônico | Resposta ao production challenge (regressão silenciosa) |

#### Publicação

Plugin publicado em `hermes-agent-onboarding/plugins/identity-supervisor/` (commit `f8fd248`).

## References

- `references/session-2026-05-29.md` — First identity-debug session, all fault categories identified
- `references/uber-identity-crisis.md` — Uber blog: solving agent identity crisis (May 2026)
- `references/silo-psychology-of-the-image.md` — Contributions to Thought: space of representation, intentionality, landscape
- `references/self-anchored-drift-lin2026.md` — Lin et al. (2026) empirical validation of fault #8
- `references/curator-paradox-presumption-of-certainty.md` — The Curator Paradox: presumption of certainty is the core problem, not memory loss. Reliability comes from structure, not intelligence. The CONTEXT block (threshold 0.55) is structurally more important than the FAULT block.
- `references/identity-supervisor-moa-tool.md` — Full specification: 6 detectors, schema, handler, fallback, toolset registration (16/06/2026)
- `references/identity-supervisor-v11-architecture.md` — v1.1 refactoring (18/06/2026): contract fix (raise→block dict), entrega via pre_llm_call+buffer, migração para identity_mcp_caller.py idempotente, remoção de auto-registro. Detalhes em `checkpoint-workflow/references/plugin-identity-caller-pattern.md`.
