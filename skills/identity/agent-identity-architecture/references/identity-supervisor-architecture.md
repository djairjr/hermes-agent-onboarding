# identity-supervisor — Plugin Hermes para detecção de deriva

**Criado:** 16/06/2026
**Localização:** `~/.hermes/plugins/identity-supervisor/`
**Skill de setup:** `identity-supervisor-setup`

## Arquitetura

Plugin Hermes (`plugins/<name>/__init__.py` com `register(ctx)`) que combina:
1. **Tool explícita:** `registry.register(name="identity_supervisor", toolset="supervisor", ...)`
2. **Hook pre_tool_call:** `ctx.register_hook("pre_tool_call", fn)` — bloqueia se `<supervisor>` não lido
3. **Hook post_tool_call:** `ctx.register_hook("post_tool_call", fn)` — registra falhas no identity_db

## Arquivos

```
~/.hermes/plugins/identity-supervisor/
├── __init__.py       ← register(ctx) + hooks
├── detectors.py     ← 6 detectores (D1-D6)
├── supervisor.py    ← handler + LLM backend configurável
├── logger.py        ← logs estruturados JSONL (~/.hermes/logs/identity_supervisor.jsonl)
└── README.md        ← documentação
```

## LLM backend

**Padrão:** Ollama local com gemma3:12b (zero custo, privacidade total, offline)
**Alternativo:** Qualquer API OpenAI-compatible via env vars:
- `SUPERVISOR_LLM_URL`
- `SUPERVISOR_LLM_MODEL`
- `SUPERVISOR_LLM_API_KEY`

**Fallback sem LLM:** Template fixo no locale do sistema (português ou inglês).

## Dependências

Zero pacotes pip — apenas stdlib Python: json, re, logging, os, subprocess, sys, time, urllib.request, sqlite3, typing.

| Dependência | Obrigatória? | Alternativa se faltar |
|---|---|---|
| Python 3.8+ | ✅ | Não funciona sem |
| identity_db.py + pgvector | ✅ | D1, D3, D5 não funcionam |
| LLM backend | ❌ (recomendado) | Fallback template fixo |
| Session DB (Hermes) | ✅ | Hook não bloqueia |

## Instalação

```bash
cp -r plugins/identity-supervisor ~/.hermes/plugins/
hermes plugins enable identity-supervisor
# Depois: hermes chat -s identity-supervisor-setup
```

## Hierarquia

```
USUÁRIO → SUPERVISOR → AGENTE
```