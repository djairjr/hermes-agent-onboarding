# Hermes 0.16 Plugin Contract — Hook Return Values & PluginContext API

Mapa do contrato oficial do Hermes Agent 0.16.0 para desenvolvimento de
plugins. Validado empiricamente em 18/06/2026 durante o design da
correção do `identity-supervisor`.

**Fonte primária:** `~/.hermes/hermes-agent/hermes_cli/plugins.py`
(2046 linhas) — código-fonte local do Hermes 0.16.0.
**Fonte secundária:** `agent/turn_context.py:318-343` (injection logic).

## PluginContext (a `ctx` que o plugin recebe em `register(ctx)`)

Métodos relevantes para plugins que fazem observação/intercepção:

| Método | Função |
|---|---|
| `register_tool(name, toolset, schema, handler, check_fn=None, requires_env=None, ...)` | Tool no registry global. `override=True` substitui built-in. |
| `register_hook(hook_name, callback)` | Hook em `VALID_HOOKS`. Unknown hook names = warning + ainda registra. |
| `inject_message(content, role='user')` | Injeta msg na conversa ativa. Se agent rodando, faz interrupt; se idle, fila como próximo input. **Não preserva prompt cache.** |
| `dispatch_tool(tool_name, args, **kw)` | Dispara tool via registry, com parent_agent context automático. |
| `llm` (property) | `agent.plugin_llm.PluginLlm` facade — LLM host-owned (sem precisar de API key). Gated via `plugins.entries.<plugin_id>.llm.*` config. |

## Lista de hooks válidos (`VALID_HOOKS` em `plugins.py:128-170`)

**Todos os hooks são observers-by-default** (retorno é coletado em lista
mas ignorado), com exceções explícitas marcadas.

| Hook | Frequência | Retorno com efeito? |
|---|---|---|
| `pre_tool_call` | 1x por tool call | **SIM** — `{"action": "block", "message": "..."}` |
| `post_tool_call` | 1x por tool call | não |
| `transform_terminal_output` | 1x por terminal result | não (1ª string não-None vence) |
| `transform_tool_result` | 1x por tool result | não (1ª string não-None vence) |
| `transform_llm_output` | 1x por turno | não (1ª string não-None vence) |
| `pre_llm_call` | 1x por turno | **SIM** — `{"context": "..."}` ou string pura |
| `post_llm_call` | 1x por turno | não |
| `pre_api_request` | 1x por API call | não |
| `post_api_request` | 1x por API call | não |
| `api_request_error` | em erro | não |
| `on_session_start` / `on_session_end` / `on_session_finalize` / `on_session_reset` | sessão | não |
| `subagent_start` / `subagent_stop` | subagent | não |
| `pre_gateway_dispatch` | por msg gateway | **SIM** — `{"action": "skip|rewrite|allow"}` |
| `pre_approval_request` / `post_approval_response` | por approval | **NÃO (observers only)** — doc: "use pre_tool_call to block a tool before it reaches approval" |

## Contrato de bloqueio em `pre_tool_call`

**Fonte:** `plugins.py:1860-1907` (`get_pre_tool_call_block_message`).

**Forma esperada do retorno (para bloqueio):**
```python
{"action": "block", "message": "Motivo do bloqueio"}
```

**Comportamento do core:**
1. Hooks chamados via `invoke_hook("pre_tool_call", ...)` (linha 1886)
2. Cada retorno dict inspecionado: precisa ter `action="block"` E `message` (string não-vazia)
3. **Primeiro bloco válido vence** (linha 1898-1905)
4. Retornos inválidos são **silenciosamente ignorados** — observer plugins não-aderentes continuam funcionando
5. Se bloqueio encontrado, `tool_executor` (model_tools.py:1048-1064):
   - Substitui resultado por `json.dumps({"error": block_message})`
   - Dispara `post_tool_call` com `status="blocked"`, `error_type="plugin_block"`
   - **NÃO mata o tool_call abruptamente** — devolve erro estruturado pro LLM

**Anti-pattern (causa "trava"):** `raise RuntimeError(...)` em vez de
`return {"action": "block", ...}`. O core engole a exceção
(`model_tools.py:1045-1046`):
```python
except Exception as _hook_err:
    logger.debug("pre_tool_call hook error: %s", _hook_err)
```
Resultado: tool_call prossegue, LLM não vê sinal, e dependendo do
caller acima, o `raise` quebra paths que esperam dict/None.

## Contrato de injeção em `pre_llm_call`

**Fonte:** `plugins.py:1658-1693` (`invoke_hook`) + doc em `turn_context.py:318-343`.

**Forma esperada:**
```python
{"context": "texto a injetar"}
# ou simplesmente:
"texto a injetar"  # equivalente
```

**Comportamento do core:**
1. Múltiplos contextos concatenados com **double newline**
2. Ordem de concatenação: alfabética por diretório de plugin
3. **Injetado na MENSAGEM DO USUÁRIO do turno seguinte** — NÃO no system prompt (preserva prompt cache, "sacred" per `AGENTS.md`)
4. **Efêmero** — não persiste no session DB
5. Erros no hook = warning + tool loop segue

**Caso de uso:** injetar tag `<supervisor>` como system-reminder
assíncrono. Plugin coleta tag em buffer via `pre_tool_call`, esvazia em
`pre_llm_call` retornando `{"context": "<supervisor>...</supervisor>"}`.

## Configuração de habilitação do plugin

```yaml
plugins:
  enabled: [...]   # allow-list (opt-in) — ausência = nada habilitado
  disabled: [...]  # deny-list — plugin aqui nunca carrega
```

**Ordem de precedência (descoberta de plugins):**
1. Bundled: `<repo>/plugins/<name>/`
2. User: `~/.hermes/plugins/<name>/` ← plugins locais do Djair
3. Project: `./.hermes/plugins/<name>/` (opt-in via `HERMES_ENABLE_PROJECT_PLUGINS`)
4. Pip: entry-point group `hermes_agent.plugins`

Colisão: source posterior sobrescreve anterior.

## PluginContext.llm — LLM host-owned

`ctx.llm` retorna `agent.plugin_llm.PluginLlm` facade. Permite chamar o
LLM ativo do usuário (mesmo modelo/auth) sem trazer API key própria.

**Override de capability:** gated via `plugins.entries.<plugin_id>.llm.*`
no config.yaml. Fail-closed por padrão.

## Regras operacionais críticas (citadas em AGENTS.md)

1. **Prompt cache é sacred.** Nada que muta contexto passado, troca
   toolsets ou rebuilda system prompt mid-conversation. Única exceção:
   context compression.
2. **Core é waist estreita; capability nas edges.** New model tools
   custam em todo API call. Preferir: extend existing → CLI command +
   skill → service-gated tool (`check_fn`) → plugin → MCP server → new
   core tool (último recurso).
3. **Mensagem injectada em pre_llm_call vai pra USER MSG, não system prompt.**

## Anti-patterns observados (identity-supervisor)

| Anti-pattern | Consequência | Correção |
|---|---|---|
| `raise RuntimeError("SUPERVISOR_BLOCK...")` em `pre_tool_call` | Engolido pelo core, tool_call prossegue, "trava" aleatória | `return {"action": "block", "message": "..."}` |
| Busca `<supervisor>` em `state.db` SQLite via SQL direto | Frágil, lento, contrato não-oficial | Buffer in-memory + `pre_llm_call` retorna `{"context":...}` |
| Auto-registro de fault no `post_tool_call` | Flood silencioso (insert_fault não é idempotente) | Diff antes de insert OU remover auto-registro |
| `subprocess.run(['python3', 'identity_db.py', ...])` para cada tool call | 4 subprocesses por tool, latência 10-50ms cada | Migrar para `mcp_identity_*` via... (não há SDK no Python do plugin ainda) |

## Diagnóstico rápido

Se um plugin trava o agente:
1. `hermes config get plugins.disabled` — verificar se foi desabilitado
2. `cat ~/.hermes/logs/agent.log | grep -i "<plugin-name>"` — ver erros de carga
3. `hermes plugins list` — ver se está registrado
4. Testar manualmente: `python3 ~/.hermes/plugins/<name>/__init__.py` (deve carregar sem exceção)