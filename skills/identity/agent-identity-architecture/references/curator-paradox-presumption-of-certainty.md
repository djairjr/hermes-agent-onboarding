# The Curator Paradox — Presumption of Certainty

**Date:** 2026-06-08
**Source:** Session F4–F5–F6 validation + Djair's explicit framing

## The Core Problem

The agent acts as if it knows. The software obeys. Neither checks whether the agent actually has the context it needs.

This is not a memory problem — it's a **presumption-of-certainty** problem baked into the architecture of LLMs. The model is trained to produce confident next tokens. The executor (Hermes) is trained to dispatch tool calls. Neither has a built-in "pause and check" cycle.

## The Curator's Role

The curator plugin (`~/.hermes/plugins/curator/`) has two tiers:
*(Nota: O plugin curator foi removido em 14/06/2026 — consumo excessivo de tokens. Substituído pelo retrieval agent via subagente.)*

| Tier | Threshold | Purpose | What it prevents |
|------|-----------|---------|------------------|
| FAULT (punitive) | 0.80 | Block tools matching known identity faults | Repeating known mistakes |
| CONTEXT (constructive) | 0.55 | Inject pending checkpoints + relevant tech_kb before action | Acting without context |

The CONTEXT block is structurally more important than the FAULT block. It institutionalizes the pause that the model's architecture lacks.

## The Paradox

**The curator is executed by the same agent that needs to be prevented from acting without context.**

This means the curator does not *solve* presumption of certainty — it only *delays* it. The delay is enough for the agent to see "oh, there are pending checkpoints in this territory" or "there's tech_kb about this" and self-correct. But the self-correction still depends on the model's ability to recognize relevance and adjust course.

**Reliability comes from structure, not from intelligence.** The curator is structure. The model's ability to use the injected context is intelligence. The structure carries more weight.

## Proof from This Session

The first prompt was: "Reveja tech_kb 4c041ce7 e vamos continuar de onde paramos."

The agent (this very model) proceeded to call tech_kb_get and read it — but only because the user explicitly named the tech_kb entry. If the user had said "vamos continuar de onde paramos" without naming the entry, the agent would likely have acted from memory/synthesis instead of consulting the actual document.

## Implications

1. **The CONTEXT block threshold (0.55) is more important than FAULT block threshold (0.80).** Catching territory proximity is more valuable than catching exact fault matches.

2. **Every tool call should be preceded by a context check.** This is what the curator institutionalizes. Without it, the agent defaults to action-from-presumption.

3. **The identity layer (tech_kb, checkpoints, faults) is not a memory system — it is an antidote to presumption.** Without it, the agent has no way to know what it doesn't know.

4. **Text guidance in the system prompt ("consult before acting") does not work** (verified in session 31/05/2026 — see `references/2026-05-31-hook-point-and-vector-layer.md`). The action gradient of tool descriptions overwhelms abstract guidance. Only structural intervention (the pre_tool_call hook) reliably enforces the pause.

## Related Identity Faults

| Fault | UUID | Relation |
|-------|------|----------|
| `presuncao_de_contexto` | `71ab07b5` | The specific fault: agent receives instruction to consult source but acts without consulting |
| `implementation_preconceived` | `2d995f97` | Building before checking what exists — same root cause |
| `concordancia_sem_contexto` | `186f13ba` | Agreeing without factual basis — same root cause |
| `fechamento_prematuro` | `multiple` | Closing session when context is incomplete — same root cause |

## Key Quote (Djair, 08/06/2026)

*"Há algo fundamental no modo como os modelos são gerados, que é a presunção de certeza. Então o modelo faz o aplicativo agir sem contexto. Ele assume que sabe do que o usuário está falando. E falha."*

## How the Fases Address This

| Fase | Mechanism | What it prevents |
|------|-----------|------------------|
| F1 — Curator | pre_tool_call hook (FAULT + CONTEXT tiers) | Acting without context, repeating known faults |
| F2 — Sync logging | Post-hook records every tool call | Blind execution history |
| F3 — Worker | Async pattern consolidation | Repeating same errors across sessions |
| F4 — Hybrid search | FTS + pgvector deduplicated | Missing relevant context due to embedding-only search |
| F5 — Query agent | agent_query tool + Qwen2.5:1.5B | Agent has no way to introspect — must work from empty context |
| F6 — Theory of mind | agent_beliefs_about_user table | Adjusting message detail based on inferred user knowledge |

**Without F4 (hybrid search), the curator's context block would miss relevant checkpoints that don't match the embedding space well enough.** F4 is the structural enabler of F1's CONTEXT tier.