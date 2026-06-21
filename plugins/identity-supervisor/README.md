# Identity Supervisor — Plugin Hermes

Supervisor local que detecta padrões de deriva no agente principal.
Usa 6 detectores estruturais + LLM backend configurável (Ollama local por padrão)
para gerar mensagens `<supervisor>`.

**Hierarquia:** USUÁRIO > SUPERVISOR > AGENTE
**Idioma:** O supervisor se comunica no idioma do usuário (detectado pelo LLM ou locale)

## Requisitos

| Dependência | Obrigatória? | Para quê | Alternativa se faltar |
|---|---|---|---|
| Python 3.8+ | ✅ Sim | Runtime do plugin | Não funciona sem |
| Hermes Agent (com suporte a plugins) | ✅ Sim | Plataforma do plugin | Não funciona sem |
| `identity_db.py` + pgvector local | ✅ Sim | Consultar `failed_attempts` | D1, D3, D5 não funcionam (D2, D4, D6 operam) |
| LLM backend (Ollama ou API remota) | ❌ Não (recomendado) | Mensagens `<supervisor>` em linguagem natural | Fallback para template fixo |
| Session DB (SQLite) | ✅ Sim (Hermes já tem) | Hook pre_tool_call | Hook não bloqueia (tool explícita funciona) |

**Nenhum pacote pip externo é necessário.** Apenas stdlib Python.

### LLM backend padrão: Ollama local

**Benefícios:** zero custo de API, latência ~200-500ms, privacidade total (dados não saem da máquina), funciona offline.

```bash
# Instalar Ollama
curl -fsSL https://ollama.com/install.sh | sh

# Baixar modelo recomendado (8.1GB)
ollama pull gemma3:12b

# Alternativos mais leves
# ollama pull qwen2.5:7b   (4.4GB)
# ollama pull phi4:latest  (~3GB)
# ollama pull llama3.2:3b  (1.9GB)
```

### LLM backend alternativo: API remota

Qualquer API compatível com OpenAI Chat Completions (OpenRouter, Anthropic, OpenAI, DeepSeek, etc.).

```bash
export SUPERVISOR_LLM_URL=https://openrouter.ai/api/v1/chat/completions
export SUPERVISOR_LLM_MODEL=anthropic/claude-sonnet-4
export SUPERVISOR_LLM_API_KEY=sk-...
```

### Modos de operação

| Cenário | Tool explícita | Hook pre_tool_call | Mensagem <supervisor> | Logs |
|---|---|---|---|---|
| Tudo instalado | ✅ | ✅ | ✅ LLM natural | ✅ |
| Sem LLM backend | ✅ | ✅ | ✅ Template fixo (locale) | ✅ |
| Sem identity_db.py | ✅ (D2, D4, D6) | ✅ | ✅ | ✅ |
| Só stdlib Python | ✅ (D2, D4, D6) | ✅ | ✅ Template fixo | ✅ |

## Instalação

```bash
# Opção 1: Copiar para ~/.hermes/plugins/
cp -r plugins/identity-supervisor ~/.hermes/plugins/
hermes plugins enable identity-supervisor

# Opção 2: via hermes-agent-onboarding (após publicado)
git clone https://github.com/djairjr/hermes-agent-onboarding.git
cp -r hermes-agent-onboarding/plugins/identity-supervisor ~/.hermes/plugins/
hermes plugins enable identity-supervisor
```

## Configuração

Após instalar, execute o setup skill:

```bash
hermes chat -s identity-supervisor-setup
```

O skill pergunta:
1. Ollama local (padrão) ou API remota
2. Qual modelo usar
3. API key (se remoto)

## Verificação

```bash
# Plugin ativo
hermes plugins list | grep identity-supervisor

# Tool disponível (após /reset)
hermes tools list | grep identity_supervisor

# Logs do supervisor
cat ~/.hermes/logs/identity_supervisor.jsonl

# Estatísticas via Python
python3 -c "
from plugins.identity_supervisor.logger import get_stats
print(get_stats())
"
```

## Detectores

| D | Nome | Severidade | O que detecta |
|---|---|---|---|
| D1 | Ação repetida | BLOQUEIO | Tool call já falhou antes |
| D2 | Diagnóstico vazio | ALERTA | OBSERVADO/NÃO OBSERVADO ausentes |
| D3 | Tool failure sem fallback | ALERTA | Tool falhou e resposta é modificar código |
| D4 | Especulação | ALERTA | "talvez", "parece", "possivelmente" |
| D5 | Fechamento prematuro | ALERTA | Subgoal completo com falhas recentes |
| D6 | Loop mesma estratégia | BLOQUEIO | Mesma tool 2+ vezes consecutivas |

## Uso

### Modo 1 — Tool explícita (recomendado)

O agente chama `identity_supervisor` após cada `<reflection>`:

```
<reflection>
1. Subgoal atual: diagnosticar falha X
2. Está completo? NÃO
3. OBSERVADO: foo
   NÃO OBSERVADO: bar
4. Próxima ação: mcp_identity_search_tech_kb(query="X")
</reflection>
<decision>action</decision>
<content>mcp_identity_search_tech_kb(query="X")</content>
```

→ chama `identity_supervisor(reflection="...", tool_history=[...])`

### Modo 2 — Hook automático

O hook `pre_tool_call` bloqueia tool calls se uma tag `<supervisor>` não processada existir na sessão. O agente recebe erro e precisa processar o supervisor antes de continuar.

## Logs

Todas as execuções são registradas em:

```
~/.hermes/logs/identity_supervisor.jsonl
```

Formato JSONL:

```json
{"timestamp":"2026-06-16T12:00:00.000Z","event":"supervisor_run","detector":"D1","severity":"BLOQUEIO","detail":"...","used_llm":true,"latency_ms":150.0}
```

## Arquivos

```
~/.hermes/plugins/identity-supervisor/
├── __init__.py       ← register() + hooks pre/post tool_call
├── detectors.py     ← 6 detectores (D1-D6)
├── supervisor.py    ← handler + LLM backend configurável
├── logger.py        ← logs estruturados JSONL
└── README.md        ← esta documentação
```

## Troubleshooting

**Tool não aparece:** `hermes tools enable supervisor` + `/reset`

**LLM offline:** A tool não aparece (`check_fn` retorna False). O agente opera sem supervisor até o LLM voltar. Detectores continuam funcionando em fallback.

**Falso positivo:** Ajuste os detectores em `detectors.py`. Cada detector é uma função pura — fácil de modificar ou desabilitar.

**Logs vazios:** Verificar se `~/.hermes/logs/` existe e tem permissão de escrita.

**Erro "SUPERVISOR_BLOCK":** O hook `pre_tool_call` bloqueou uma ação porque há tag `<supervisor>` não processada ou um padrão de erro conhecido foi detectado. Processe o supervisor e tente novamente.

## Referências

- **Vinay (2025)** — "Failure Modes in LLM Systems: A System-Level Taxonomy for Reliable AI Applications" (arXiv:2511.19933v2). Taxonomia de 15 failure modes que validam nossa abordagem.
- **Djair Guilherme (2026)** — "The LLM Industrial Complex: A Critical Analysis from the Trenches" (Substack). Análise crítica dos LLMs como dispositivos de qualidade inferior ao compilador, fundamentando a necessidade de uma camada de auditoria externa.
- **OWASP Top 10 for LLM Applications (2023-2024)** — LLM01 a LLM10 cobrem riscos de segurança que complementam nossa taxonomia de falhas comportamentais.
- **Tech_kb entries:** `7a4fad5c` (9 vícios de fábrica), `92518269` (Vinay 2025), `62728b5c` (artigo Substack).