# Self-Anchored Drift — Lin et al. 2026

**Paper:** "Same Evidence, Different Answers: Canonical-Context On-Policy
Distillation for Multi-Turn Language Models"
**Authors:** Zizhuo Lin, Quanling Liu, Jinsheng Quan, et al. (Zhejiang Univ.)
**arXiv:** 2605.30251v1, May 2026
**Link:** https://arxiv.org/html/2605.30251v1

## Relevance to Identity Fault #8

The paper provides empirical validation for fault #8 ("tool called before
reading existing context"). The core finding:

> "When a clean FULL prompt and a RAW-SHARDED conversation contain the
> same complete user evidence, the model should still arrive at the same
> answer. [...] A key reason for this gap is **self-anchored drift**:
> responses produced under partial information introduce unsupported
> assumptions, and those assumptions later distort the final answer."

Replace "assistant replies under partial information" with "tool calls
initiated before reading the full system prompt" and the paper directly
describes the Hermes failure mode documented in fault #8.

## Key Metrics

- **32% average relative improvement** in RAW-SHARDED performance across
  6 task families (math, code, function calling, text-to-SQL, table-to-text,
  summarization) using CCOPD on Qwen3-8B
- **Self-Anchor Attention Ratio (SAAR)**: quantifies how much the model
  attends to its own prior outputs versus user evidence
- **Pollution stress tests**: base model collapses from 90.3% to 33.0%
  under wrong-answer anchors; CCOPD remains at 89.3%

## Complementary Approaches

| Layer | Problem | Solution |
|-------|---------|----------|
| Training (Lin et al.) | Model learns to drift under sharded context | CCOPD distillation |
| Inference (RFC-001) | Agent acts before reading full context | Preflight barrier + auto-injection |

## How it maps to Hermes

- **Self-anchored drift** → the agent calls session_search (a "reply under
  partial information") before reading memory already in the prompt
- **CCOPD** → aligns the model's behavior under raw-sharded context with
  full-context behavior (equivalent to "read your own prompt first")
- **SAAR** → could be used to evaluate preflight effectiveness by measuring
  attention to system prompt vs. attention to self-generated tool calls

## Implementation reference

A concrete framework-level implementation of the inference-side solution is
in `docs/proposals/001-context-preflight.md` (djairjr/hermes-agent fork,
branch `proposals/context-preflight-rfc`). Phase 1 is implemented in:

- `agent/prompt_builder.py` — CONTEXT_PREFLIGHT_GUIDANCE constant
- `agent/system_prompt.py` — injection in stable tier, between identity
  and tool guidance
- `agent/agent_init.py` — config toggle `agent.context_preflight` (default: true)

## Scripts

- `~/hermes-backup/preflight/apply.sh` — apply Phase 1 to running Hermes
- `~/hermes-backup/preflight/revert.sh` — revert Phase 1
