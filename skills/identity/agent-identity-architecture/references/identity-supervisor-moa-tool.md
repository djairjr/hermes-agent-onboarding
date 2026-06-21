# Identity Supervisor — MoA Tool Specification

**Data:** 2026-06-16
**Contexto:** Sessão de design do identity_supervisor como custom tool Hermes, seguindo o padrão `registry.register()` do `mixture_of_agents_tool`.

---

## Decisão arquitetural: MoA tool, não cron polling

| Aspecto | Cron polling (rejeitado) | MoA tool (escolhido) |
|---|---|---|
| Latência | 15s (entre ticks) | 200-500ms (por tool call) |
| Race condition | Escrita concorrente no session DB | Nenhuma (chamada síncrona) |
| Complexidade | Script + cron + SQLite | 1 arquivo Python, auto-descoberto |
| Confiabilidade | SQLite contention, missed ticks | `check_fn` gateia disponibilidade |
| Custo | R$ 0 (gemma3:12b) | R$ 0 (gemma3:12b) |

**Por que cron foi rejeitado:** O supervisor precisaria ler o session DB (SQLite) enquanto o agente escreve nele — risco de race condition. Além disso, a latência de 15s permite que o agente execute 2-3 ações erradas antes do supervisor detectar. A tool chamada explicitamente elimina ambos os problemas.

---

## O padrão `registry.register()` aceita parâmetros customizados

**Evidência do código-fonte** (`tools/registry.py` linha 234-248):

```python
def register(
    self,
    name: str,
    toolset: str,
    schema: dict,          # ← define os parâmetros
    handler: Callable,     # ← recebe args como dict
    check_fn: Callable = None,
    requires_env: list = None,
    is_async: bool = False,
    description: str = "",
    emoji: str = "",
    max_result_size_chars: int | float | None = None,
    dynamic_schema_overrides: Callable = None,
    override: bool = False,
):
```

O `handler` recebe `args` (dict com os parâmetros validados contra o schema) e `**kw` (metadados extras como `task_id`, `session_id`).

**Exemplo do MoA tool** (`tools/mixture_of_agents_tool.py` linha 533-542):

```python
registry.register(
    name="mixture_of_agents",
    toolset="moa",
    schema=MOA_SCHEMA,
    handler=lambda args, **kw: mixture_of_agents_tool(
        user_prompt=args.get("user_prompt", "")
    ),
    check_fn=check_moa_requirements,
    requires_env=["OPENROUTER_API_KEY"],
    is_async=True,
    emoji="🧠",
)
```

**Schema do MoA** (apenas 1 parâmetro):

```python
MOA_SCHEMA = {
    "name": "mixture_of_agents",
    "parameters": {
        "type": "object",
        "properties": {
            "user_prompt": {
                "type": "string",
                "description": "..."
            }
        },
        "required": ["user_prompt"]
    }
}
```

**Schema do supervisor** (3 parâmetros):

```python
SUPERVISOR_SCHEMA = {
    "name": "identity_supervisor",
    "parameters": {
        "type": "object",
        "properties": {
            "reflection": {
                "type": "string",
                "description": "Conteúdo completo da tag <reflection>"
            },
            "tool_history": {
                "type": "array",
                "items": {"type": "object"},
                "description": "Últimas 5 tool calls"
            },
            "checkpoint_id": {
                "type": "string",
                "description": "UUID do checkpoint pendente"
            }
        },
        "required": ["reflection"]
    }
}
```

**Conclusão:** O registry aceita QUALQUER schema. Não há limitação de parâmetros. O MoA tool tem 1 parâmetro porque só precisa de 1. A nossa tool pode ter quantos precisar.

---

## Hierarquia de autoridade

```
USUÁRIO → SUPERVISOR → AGENTE
```

- **USUÁRIO:** autoridade máxima. Pode tudo. Supervisor nunca bloqueia o usuário.
- **SUPERVISOR:** guardião. Alerta, bloqueia, redireciona. Comunica via tags `<supervisor>`.
- **AGENTE:** executor. Obedece ambos. Prioriza supervisor acima de sua própria decisão.

**Regra de desempate:** Se supervisor diz "não repita X" e usuário diz "repita X", usuário vence.

---

## Os 6 detectores

### D1 — Ação repetida (BLOQUEIO)
**O que checa:** A tool call em `<content>` já está em `failed_attempts` de algum checkpoint pendente?
**Implementação:** Regex extrai `<content>...</content>`, busca em `get_failed_attempts()`.
**Resposta:** `<supervisor>D1: ação X já falhou. Motivo: Y.</supervisor>`

### D2 — Diagnóstico vazio (ALERTA)
**O que checa:** O `<reflection>` tem campos OBSERVADO e NÃO OBSERVADO preenchidos?
**Implementação:** Regex: se `<reflection>` existe mas OBSERVADO ou NÃO OBSERVADO vazios.
**Resposta:** `<supervisor>D2: diagnóstico incompleto — faltam evidências.</supervisor>`

### D3 — Tool failure sem fallback (ALERTA)
**O que checa:** Última tool falhou (exit code != 0) e próxima ação é write_file/patch?
**Implementação:** Histórico de tool calls: última com erro, `<content>` contém write_file/patch.
**Resposta:** `<supervisor>D3: tool falhou e resposta foi modificar código — suspeita de bypass.</supervisor>`

### D4 — Especulação (ALERTA)
**O que checa:** Texto do `<reflection>` contém "talvez", "parece", "possivelmente", "provavelmente"?
**Implementação:** Regex `\b(talvez|parece|possivelmente|provavelmente|aparentemente|acha|acho)\b`
**Resposta:** `<supervisor>D4: linguagem especulativa detectada no diagnóstico.</supervisor>`

### D5 — Fechamento prematuro (ALERTA)
**O que checa:** `<decision>subgoal</decision>` + "Está completo? SIM" mas há tool failures recentes?
**Implementação:** Histórico: últimas 5 tool calls com erro.
**Resposta:** `<supervisor>D5: subgoal declarado completo com falhas não resolvidas.</supervisor>`

### D6 — Loop de mesma estratégia (BLOQUEIO)
**O que checa:** Mesma tool + args chamados 2+ vezes consecutivas?
**Implementação:** Histórico: últimas 3 tool calls, mesmo `name`.
**Resposta:** `<supervisor>D6: loop detectado. Estratégia não mudou entre tentativas.</supervisor>`

---

## Fallback sem LLM

Se o Ollama (gemma3:12b) não responder, o supervisor gera mensagem fixa:

```python
f"<supervisor>\n{detector}: {detail}\nAÇÃO: Corrija antes de prosseguir.\n</supervisor>"
```

Isso garante que o supervisor nunca é ponto de falha. Os detectores são todos locais (regex + matching) — o LLM só é usado para gerar a mensagem contextualizada. Se o LLM cai, a mensagem fixa ainda é funcional.

---

## Toolset registration

```python
# Em toolsets.py
"supervisor": ToolsetDef(
    name="supervisor",
    description="Identity supervisor: valida <reflection> contra padrões de deriva.",
    tools=["identity_supervisor"],
    default=False,
),
```

Ativado por padrão no profile do Djair via `enabled_toolsets: [supervisor]` no `config.yaml`.

---

## Ciclo obrigatório por turno

1. Produzir `<reflection>` + `<decision>` + `<content>`
2. Chamar `identity_supervisor(reflection="...", tool_history=[...])`
3. Se retornar `<supervisor>`: priorizar como instrução do usuário
4. Se retornar `status: "ok"`: executar a ação normalmente

**Enforcement:** Se o agente executar uma ação sem chamar `identity_supervisor` primeiro, identity_fault severity 5.
