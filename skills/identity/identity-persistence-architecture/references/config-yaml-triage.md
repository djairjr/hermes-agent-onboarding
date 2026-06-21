# config.yaml Triage — Reconstruindo Transições de Estado via Backups

Técnica de diagnóstico para responder a perguntas do tipo "o que mudou
no config?" usando o histórico de backups automáticos que o Hermes cria.
Validada em 18/06/2026 durante o conserto do `identity-supervisor`.

## Padrão de backups do Hermes

O Hermes cria backups automáticos com timestamps sempre que edita
`~/.hermes/config.yaml`. Padrões de nome:

| Padrão | Significado |
|---|---|
| `config.yaml.bak.YYYYMMDD_HHMMSS` | Backup pré-edição normal (timestamp contíguo) |
| `config.yaml.corrupt.YYYYMMDD-HHMMSS.bak` | Backup antes do Hermes tentar recuperar um YAML quebrado |
| `config.yaml.broken` | Última configuração quebrada conhecida |

Exemplo real (18/06/2026 12:13):
```
config.yaml
config.yaml.bak.20260506_102842    ← mais antigo
config.yaml.bak.20260614_090917    ← estado bom conhecido (pré-update)
config.yaml.bak.20260615_identity_fix   ← após uma edição específica
config.yaml.corrupt.20260618-101754.bak  ← antes de tentar recovery em 18/06 10:17
config.yaml.broken               ← última quebra conhecida
```

## Workflow de triage

### 1. Listar backups em ordem cronológica

```bash
ls -la ~/.hermes/config.yaml* | grep -E "bak|corrupt|broken" | sort -k9
```

### 2. Identificar o estado bom conhecido mais recente

Procure pelo backup cujo conteúdo **você sabe que funcionava** — geralmente
o mais próximo da última sessão "ok" antes do problema atual.

### 3. Diff estrutural entre backups (não linha-a-linha!)

⚠️ `diff` direto vai gerar **milhares de linhas de ruído** porque a
indetação (4 vs 6 espaços) e a ordem de chaves muda entre versões.
Use o extrator abaixo.

```python
import re
from pathlib import Path

def extract_mcp_servers(path):
    text = Path(path).read_text()
    m = re.search(r'^mcp_servers:\s*\n(.*?)(?=^[a-z_])', text, re.MULTILINE | re.DOTALL)
    if not m:
        return {}
    servers = {}
    current = None
    for line in m.group(1).splitlines():
        m1 = re.match(r'^(\s+)([a-z][a-z0-9_-]*):\s*$', line)
        if m1:
            current = m1.group(2)
            servers[current] = {'enabled': None}
            continue
        if current is None:
            continue
        m2 = re.match(r'^\s+enabled:\s*(true|false)\s*$', line)
        if m2:
            servers[current]['enabled'] = m2.group(1) == 'true'
    return servers

for label, path in [('ATUAL', 'config.yaml'),
                    ('BACKUP_X', 'config.yaml.bak.YYYYMMDD_HHMMSS'),
                    ('CORRUPT', 'config.yaml.corrupt.YYYYMMDD-HHMMSS.bak')]:
    servers = extract_mcp_servers(path)
    print(f'{label} ({len(servers)}):')
    for name in sorted(servers):
        flag = '✓' if servers[name]['enabled'] is True else ('✗' if servers[name]['enabled'] is False else '?')
        print(f'  {flag} {name}')
```

### 4. Diff de outras seções-chave

```bash
# Plugins
for f in config.yaml config.yaml.bak.* config.yaml.corrupt.*; do
    echo "=== $f ==="
    grep -A3 "^plugins:" "$f" 2>/dev/null
done

# identity_mcp / identity block (caso esteja usando bloco errado)
for f in config.yaml config.yaml.bak.*; do
    echo "=== $f ==="
    grep -nE "^\s+identity:|mcp\." "$f" 2>/dev/null | head -5
done
```

## Anti-patterns comuns a procurar

| Sintoma no YAML | Causa comum | Correção |
|---|---|---|
| `mcp.servers:` (chave com ponto) | `config_mcp_key_contamination` fault — chaves aninhadas com ponto são interpretadas como string única, não como dict | Trocar para `mcp_servers:` (top-level) |
| Bloco `mcp_servers:` ausente mas script MCP existe | Update do Hermes reseteou config; Djair esqueceu de reinserir | Reinserir manualmente (Djair fez em 18/06 12:13) |
| `plugins.enabled: []` + `plugins.disabled: [plugin-X]` | Plugin foi desabilitado intencionalmente mas está sem opt-in para reabilitar | Mover para `plugins.enabled` E remover de `disabled` (a 2ª condição nega a 1ª) |
| Backup `config.yaml.corrupt.*.bak` presente | YAML teve parse error — Hermes salvou antes de tentar recovery | Inspecionar `config.yaml.broken` e `config.yaml.corrupt.*.bak` para entender o erro |

## Caso de uso concreto (18/06/2026)

**Pergunta de Djair:** "Na atualização do Hermes, o config.yaml foi refeito e os MCPs não estavam carregados."

**Investigação:**
1. `ls ~/.hermes/config.yaml.bak.*` mostrou 12 backups + 1 `.corrupt` + 1 `.broken`
2. Diff estrutural revelou: 24 MCPs presentes no backup `20260615_identity_fix`, todos com `enabled: true`
3. Diff do `corrupt` mostrou: mesmos 24 MCPs, também com `enabled: true`
4. Conclusão: o **YAML nunca perdeu os MCPs**. `hermes mcp list` retornou "No MCP servers configured" mas o arquivo continha a config. Bug do `hermes mcp list` ou cache stale — **não confiar nesta saída**.
5. Causa raiz real: Djair **não** tinha visto o config, só o output do CLI. Editou config.yaml re-inserindo o bloco (operação manual) pensando que estava faltando.

**Lição:** `hermes mcp list` é fonte **não-confiável** para inferir
disponibilidade. Única fonte confiável: as tools `mcp_identity_*`
respondem nesta sessão?

## Restore seguro (quando o estado bom é claro)

```bash
# Backup do estado atual (preserva evidência)
cp ~/.hermes/config.yaml ~/.hermes/config.yaml.bak.pre-restore-$(date +%Y%m%d_%H%M%S)

# Restore
cp ~/.hermes/config.yaml.bak.YYYYMMDD_HHMMSS ~/.hermes/config.yaml

# Validar parse
python3 -c "import yaml; yaml.safe_load(open('~/.hermes/config.yaml'))" \
    && echo "YAML válido" || echo "YAML quebrado — restore falhou"
```

⚠️ **Nunca** restore cego. Verifique que o backup tem plugins esperados,
MCPs esperados, e que o Djair não editou nada importante entre o backup
e o estado atual.