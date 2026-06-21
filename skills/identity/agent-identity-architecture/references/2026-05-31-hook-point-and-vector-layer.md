# 2026-05-31 — Hook Point, Vector Layer, and the session_checkpoints Museum Problem

## The Structural Problem: Action Gradient

The executor (Hermes software) has a built-in bias: **tool calls have higher action gradient than reading text**. When the model chooses between:

- "Read MEMORY.md" (looks like doing nothing)
- "Call session_search('PR #337')" (looks like doing something)

It picks the tool. Always. Text-based countermeasures in the stable tier (SOUL.md, CONTEXT_PREFLIGHT_GUIDANCE, context-bridge protocol) all fail for the same reason: they compete with tool descriptions that have vivid names and parameters.

## Verified Hook Point

After reading `agent/conversation_loop.py` (~4700 lines) and `model_tools.py`:

| Attempt | Location | Result |
|---|---|---|
| SOUL.md text | stable tier of system prompt | Fails — text can't compete with tool action gradient |
| CONTEXT_PREFLIGHT text in prompt_builder.py | stable_parts → system prompt | Same failure — text is text |
| Between API response (L1571) and _execute_tool_calls (L3840) | conversation_loop.py | ~3200 lines of validation/truncation/fallback — not clean |
| **handle_function_call() (L802)** | **model_tools.py** | **EVERY tool dispatch passes here. Plugin hooks already exist (pre_tool_call at L928). Correct intercept. No core loop modification needed.** |

**Conclusion:** `handle_function_call()` at model_tools.py:802 is the correct intercept. The `get_pre_tool_call_block_message()` plugin hook (line 928) already provides the infrastructure — a plugin can return a block message and the tool call is cancelled. No source modification required, only a plugin registration.

## The Hierarchical Query Model

```
1. LOCAL CONTEXT (in prompt: MEMORY.md, SOUL.md, skills index, conversation history)
   → Free. Already in the token budget.
   → Problem: model skips this because "reading" has no action gradient.
   
2. SESSION SEARCH (local SQLite FTS5)
   → Free (local), but FTS5 is token-based not semantic.
   → No vectors. No embeddings. Pure keyword matching.
   
3. SUPABASE (tech_kb, checkpoints, faults — HTTP round-trip)
   → Costs latency and availability (as seen: 13 MCP HTTP servers failed)
   
4. WEB SEARCH (external APIs)
   → Highest cost. Last resort.
```

Djair's insight: session_search (layer 2) is **raw FTS5**. It has no vector capability. A search for "meta-skill onboarding PR" would not match "PR #337" unless the exact tokens appear. A future upgrade to a local vector store (Chroma/FAISS over session transcripts + structured data) would let layer 2 find concepts, not just exact tokens.

**But the hierarchy needs to EXIST before any layer is optimized.** The fix sequence:

1. **FIRST**: Enforce the hierarchy via handle_function_call hook (code, not text)
2. **SECOND**: Upgrade session_search to vector search (semantic, not just FTS5)
3. **THIRD**: session_search automatically cross-references tech_kb and checkpoints

## The Stale Museum Problem (session_checkpoints)

20 checkpoints, all status='pendente'. Discovered when querying Supabase.

**Root cause:** Each session created a NEW checkpoint but never closed the previous one. The agent treats "write new record" as completion, but the record-keeping cycle requires two operations:

1. CLOSE previous: `UPDATE session_checkpoints SET status='concluida' WHERE id='<prev>'`
2. INSERT new: `INSERT INTO session_checkpoints (...) VALUES (...)`

**This is the same structural problem as identity_cycle_broken:** text instructions say "close the previous" but the executor never remembers to do it. Only code enforcement would fix it — but since session_checkpoints lives in Supabase (not in the agent loop), the only enforcement is a text protocol.

**Mitigation:** Pitfall 10 added to checkpoint-workflow skill. Real fix requires the hook in handle_function_call.
