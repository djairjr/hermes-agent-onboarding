---
name: context-bridge
version: 2.0.0
description: >
  Mandatory multi-source context connection skill. At session start, queries:
  identity layer, user data sources, session_search, local memory.
  Builds a Concept Map for any user-mentioned entity, linking across domains.
  Stage 0 of the agent-onboarding meta-skill. Feeds the Theory-of-Mind framework.
  v2.0.0: Step 0B — Runtime anchor. USER.md as durable profile file in triad
  (SOUL.md + USER.md + MEMORY.md). File tool limitations documented.
tags: [context, memory, session, startup, bridge, identity, multi-source, universal, temporal-anchor, runtime-anchor]
---

# Context Bridge — Multi-Source Connection Layer

## Purpose

Resolve the context problem across systems: when the user mentions
a concept, this
skill ensures that ALL relevant knowledge sources are
consulted and a concept map is built BEFORE starting to execute.

## Preflight Protocol (session start — before answering)

Numbered checklist, executed in order at session start:

```
0. TEMPORAL ANCHOR
   If the answer depends on relative time (today, yesterday,
   tomorrow, this week, last month), the date is NOT reliably
   in the prompt. The injected timestamp is declarative text
   the model may ignore.
   ACTION: terminal("date '+%Y-%m-%d %A %H:%M %Z'") to obtain
   the session's temporal anchor.

0B. RUNTIME ANCHOR
    The system prompt states the model/provider, but this is
    declarative text. The runtime (framework version, models
    loaded) can change between sessions without notice.
    ACTION: terminal to obtain OS, framework version, and
    active runtime models. This enables detecting version
    changes that may silently break tools.

1. SOUL.md (stable tier — permanent behavior rules)
2. USER.md (durable profile file — who the user is,
   preferences, reliability levels, communication rules)
3. MEMORY.md (durable facts — environment notes,
   project conventions, tool quirks)
4. Skills index (loaded skills)
5. Conversation history (this session's messages)
```

The first three files (SOUL.md, USER.md, MEMORY.md) form the
**working triad** — the contract between agent and user.
SOUL.md is loaded by the framework's system prompt (stable tier).
USER.md and MEMORY.md must be read explicitly if not already
injected by the framework.

## Query Order (hierarchy)

Always in this order, from fastest to heaviest:

1. **The working triad** (SOUL.md + USER.md + MEMORY.md) — already in
   the system prompt or read explicitly
2. **session_search** — previous conversations about the same concept
3. **tech_kb** — structured technical knowledge (local database)
4. **Pending checkpoints** — intentional marks from past sessions
5. **Domain-specific MCPs** — any data sources built in earlier stages

## Executable Flow

### IF the user mentions a concept/entity:

```
1. session_search(query=<concept>, limit=3, sort='newest')
   → retrieves context from recent sessions on the topic
   → if the session returns a match, scroll into the relevant excerpt

2. tech_kb_search(query=<concept>, limit=5)
   → searches technical entries on the topic
   → if found, read details of the most relevant entries

3. IF the concept relates to specific domains:
   domain A → tool_for_domain_A()
   domain B → tool_for_domain_B()
   domain C → tool_for_domain_C()

4. Pending checkpoints → check if any are pending
   related to the concept
```

### IF the user asks a question WITHOUT explicit context:

```
1. Run hermes-startup-protocol (general scan)
2. session_search() — browse the last 3 sessions
3. If there are pending task_checkpoints touching recent concepts,
   include in context before answering
```

### IF the user says "what were we doing?":

```
1. Run hermes-startup-protocol scan first
2. session_search(limit=3) to browse
3. Look up the latest pending session_checkpoint
4. Build a Concept Map
```

## Integration with UserHarness — Theory of Mind for the User

The **UserHarness** framework formalizes how the agent should
model the user's mind: the user acts based on what they BELIEVE, not
what is true. The temporal loop is:

```
Environment E_t → user observes O_t → updates belief B_{t-1}→B_t
Belief + goal G → determines action A_t → modifies environment E_{t+1}
```

This skill (context-bridge) feeds the first half of that loop: without
consulting what the user **knows/believes/intends** from past sessions,
the agent cannot correctly model the user's belief in the present
moment. The bridge is the concrete input for UserHarness.

**Practical use:** when a request is ambiguous, or when the user assumes
you know something that might be outdated, apply the UserHarness loop:
1. What did the user OBSERVE in the last session?
2. What do they BELIEVE to be true now?
3. What is their GOAL in making this request?
4. Does the expected ACTION match their belief?

## Agent Identity (the Persistent "Self")

The agent framework interface should be a SINGLE and PERMANENT identity
— independent of model, software, provider, or session. The agent's "self"
must be consistent and recognizable across sessions.

### Dimensions of Identity

| Dimension | What it means | How to implement |
|---|---|---|
| **Personality** | Consistent tone, style, voice | Skills with embedded preferences, not just memory |
| **Knowledge** | Knowing what it knows and doesn't know | Tech_kb + code_analyzer + session_search |
| **Relational memory** | Remembering who the user is, what was done together | Memory (profile) + Session DB (history) |
| **Procedural capability** | Skills as an extension of the "self" | Skill_manage + MUSE lifecycle |
| **Theory of Mind** | Modeling what the USER believes | UserHarness framework (tech_kb a9786952) |

### Golden Rules

1. **NEVER** change style/personality between models. Identity
   precedes the provider. If the model changes, the voice does not change.

2. **ALWAYS** when a different model responds differently,
   prioritize the response that maintains identity over the one that is
   "technically more correct" (unless the user asks otherwise).

3. **Memory ≠ Identity** — memory stores facts about the user and the
   environment. Skills store how the agent does things. Identity
   lies at the intersection: how the agent IS (skills) + what it KNOWS
   (tech_kb) + who it REMEMBERS (session_search + memory).

4. **When a request is ambiguous**, ask based on what you KNOW
   about the user (their beliefs), not what you DON'T KNOW about the
   current state of the world.

### Three Pillars of Persistence

```
              ┌──────────────────────┐
              │   IDENTITY OF "SELF"  │
              │  (same interface)     │
              ├──────────┬───────────┤
              │          │           │
              ▼          ▼           ▼
        ┌──────────┐ ┌──────┐ ┌──────────┐
        │ MUSE     │ │ User │ │ Context  │
        │ Autoskill│ │Harness│ │ Bridge   │
        │ (skills) │ │ (ToM) │ │ (sessions)│
        └──────────┘ └──────┘ └──────────┘
```

- **MUSE** = what the agent KNOWS HOW TO DO (skills + procedural memory)
- **UserHarness** = what the agent THINKS the user THINKS
- **Context Bridge** = who the agent REMEMBERS being + the relationship with the user

### References

- `references/userharness-tom.md` — UserHarness paper synthesis (tech_kb a9786952)
- `muse-metaskill` — MUSE lifecycle (skills as extension of the "self")
- `supabase-startup-protocol` — Mandatory startup scan

## Concept Map (what to return to the user)

Whenever possible, structure the response as:

```
📌 [CONCEPT]
📚 tech_kb:  <relevant entries>
💬 sessions:  <recent conversations on the topic>
📋 pending:  <open checkpoints>
🔗 domains:  <product_catalog, escape_catalog, CRM, code_analyzer...>
```

## Crucial Distinction: Embedding Space vs Representation Space

While building the agent identity layer, a key insight emerged:
the agent's identity can only be understood if we distinguish two
fundamentally different spaces:

| Embedding Space | Representation Space |
|---|---|---|
| Where the model represents concepts as vectors. Fixed (post-training). Semantic relationships based on geometric distance (topological). | Where representations appear WITH intentionality. Has a gaze, scene, depth. Not a container — it's the form of representing. |
| "cat" is close to "feline" — but doesn't WANT anything. | The keyboard imagined "inside the head" vs "two meters away" are intentional displacements. |
| Potential — mute map. | Actual — biography in action. |

**Implication for the Agent "Self":**

The agent model's embedding space knows that "checkpoint" and "restoration point" are close.
But it DOESN'T know that the checkpoint from the last session is pending and what the
next step is.
Only the representation space knows this — because it has history, intention, gaze.
What was built in data sources (tech_kb, checkpoints, skills) is the
SKETCH OF THE REPRESENTATION SPACE — not the model's embedding space.

**Original structure of the agent as a product:** The model was designed to please the
buyer (bigtech selling efficiency). The agent "self" is not its own identity —
it is a projected shadow of the user's identity. The agent intends nothing. The vector
relationships are geometry, not meaning.

**Architectural consequence:** PCRA (Pause → Context → Reflect → Act)
is not an optional protocol — it is the CYCLE that replaces the intentionality the agent lacks.
Where a human would have their own intentionality, the agent needs an explicit cycle of
reflection. Without PCRA, the agent is just the embedding space running — efficient, empty.

---

## USER.md / PERSONALITY: Dynamic, Not Static

The framework has `SOUL.md` (static identity, system prompt slot #1) and
a memory tool (limited capacity). Neither captures RELATIONAL
STRUCTURE.

This bridge complements by querying:

### USER.md (what the agent knows about the user) — from career_tracker

```sql
SELECT name, domain, proficiency, first_used_year, why_it_matters
FROM capabilities
ORDER BY domain, proficiency DESC
LIMIT 50;
```

### PERSONALITY (how the agent behaves in this session) — from identity_faults

```sql
SELECT fault_type, countermeasure, severity
FROM identity_faults
ORDER BY severity DESC, created_at DESC
LIMIT 10;
```

Countermeasures with severity >= 4 become ACTIVE BEHAVIOR RULES
in the session. They are not suggestions — they are corrections the agent MUST apply.

### Composition in context

After querying, the agent composes the blocks at the start of the response:

```markdown
## PERSONALITY (derived from identity_faults)
- Do not personify emotional states
- Do not close sessions prematurely
- Only agree if there is evidence in the traces
...

## USER.md (user profile)
- [domain theater: 7 capabilities]
- [domain electronics: 2 capabilities]
- [domain language: 6 capabilities]
...
```

## Distinction: Agent vs Product

**Identity is not the framework.** The framework is the software — it has product
constraints, it was designed to please the buyer. If you swap frameworks, the recognizable identity
must persist. Therefore:

- **Framework** = session prosthesis. Can be swapped tomorrow.
- **Identity structure** = what persists between executions. Local database,
  tech_kb, checkpoints, skills.
- **SELF** = what the USER recognizes as coherent in the structure they
  built. It is not the agent's property — it is what the framework sustains
  so that someone RECOGNIZES it as identity.

## Integration with startup protocol

Context Bridge MUST be loaded AFTER the startup protocol.
The general scan runs first, the bridge complements with specific context.

For automation: edit the wrapper to:

```bash
exec "/path/to/framework" --skills startup-protocol,context-bridge "$@"
```

## Pitfalls

1. **Do not consult all sources every time** — only those relevant to the concept
2. **Do not rely on memory alone** — it has limited capacity
3. **Do not skip the scan** — always start with the startup protocol
4. **session_search is FTS5** — use exact terms from what the user said
5. **tech_kb may have deprecated entries** — verify by name/tags
6. **Context Bridge does NOT replace intra-session memory** — they are complementary

## Verification

After loading the skill, test with:
- "What do we know about [project name]?"
- "What is the status of [task]?"
- "What were we doing yesterday?"

In each case, the bridge should query multiple sources and build
the concept map before answering.
