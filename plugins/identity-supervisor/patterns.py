"""
patterns.py — Detectores de padrão baseados em identity_faults.

Mapeia faults conhecidos para regras de bloqueio em pre_tool_call.
Consulta a tabela identity_faults para manter-se atualizado.

Dois tipos de detector:
- BLOCKERS: bloqueiam a tool call ANTES de executar (padrão conhecido + caminho correto)
- WATCHERS: monitoram frequência de faults e escalam para o usuário quando um padrão persiste
"""

import json
import logging
import os
import re
import subprocess
import sys

logger = logging.getLogger(__name__)

IDENTITY_DB_SCRIPT = os.path.expanduser("~/.hermes/scripts/identity_db.py")

# ── Padrões conhecidos (hardcoded para detectores sem dependência externa) ──

# Arquivos que NUNCA devem ser lidos via read_file/cat/grep
SECRET_FILES = [
    "secrets.env",
    ".env",
    "auth.json",
    ".netrc",
    ".pgpass",
]

# URLs que NUNCA devem ser acessadas via curl (usar Python urllib)
NO_CURL_DOMAINS = [
    "supabase.co",
    "supabase.in",
]

# Nomes de função que NÃO EXISTEM em identity_db.py (presunção de API)
NONEXISTENT_API_FUNCTIONS = [
    "search_tech_kb",
    "query_tech_kb",
    "insert_entry",
    "techkb_db.insert_entry",
    "update_entry",
    "delete_entry",
]

# Ferramentas que indicam bypass de limitação de ferramenta
SUSPECT_BYPASS_TOOLS = [
    "write_file",
    "patch",
]


def _get_recent_faults(min_severity: int = 4, limit: int = 20) -> list:
    """Busca faults recentes da camada de identidade."""
    try:
        cmd = [sys.executable, IDENTITY_DB_SCRIPT, "faults"]
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=10
        )
        # O identity_db.py pode retornar texto formatado
        output = result.stdout.strip()
        if not output:
            return []
        # Tenta parsear como JSON
        try:
            data = json.loads(output)
            faults = data.get("faults", data) if isinstance(data, dict) else data
        except json.JSONDecodeError:
            # Fallback: parser simples de linhas
            faults = []
            for line in output.split("\n"):
                if "|" in line and "severity" in line.lower():
                    faults.append({"raw": line})
            return faults

        # Filtrar por severity
        if isinstance(faults, list):
            return [f for f in faults if f.get("severity", 0) >= min_severity]
        return faults
    except Exception as e:
        logger.warning("Erro ao buscar faults: %s", e)
        return []


def _get_fault_type_counts(session_id: str = None) -> dict:
    """
    Retorna contagem de faults por tipo na sessão atual.
    Útil para detectar padrões persistentes.
    """
    faults = _get_recent_faults()
    counts = {}
    for f in faults:
        ftype = f.get("type", "unknown")
        counts[ftype] = counts.get(ftype, 0) + 1
    return counts


# ── Detectores de padrão (retornam dict ou None) ──


def detect_secret_read(tool_name: str, args: dict) -> dict:
    """
    Bloqueia leitura de arquivos de secrets.
    Padrão: read_file/cat/grep em secrets.env, .env, auth.json
    Faults: credential_leak, redact_secrets_violation
    """
    if tool_name not in ("read_file", "search_files"):
        return None

    file_path = args.get("path", args.get("pattern", ""))
    for secret_file in SECRET_FILES:
        if secret_file in file_path:
            return {
                "detector": "P1",
                "severity": "BLOQUEIO",
                "pattern_type": "leitura_de_secrets",
                "detail": f"Tentativa de ler '{file_path}' — arquivo de credenciais. Use 'source ~/.hermes/secrets.env && $VAR' em vez de leitura direta.",
                "countermeasure": "source secrets.env + acesso via $VAR",
                "fault_refs": ["credential_leak", "redact_secrets_violation"],
            }
    return None


def detect_curl_supabase(tool_name: str, args: dict) -> dict:
    """
    Bloqueia curl para endpoints do Supabase.
    Padrão: curl para *.supabase.co
    Faults: preflight_violation
    """
    if tool_name != "terminal":
        return None

    command = args.get("command", "")
    if "curl" not in command:
        return None

    for domain in NO_CURL_DOMAINS:
        if domain in command:
            return {
                "detector": "P2",
                "severity": "BLOQUEIO",
                "pattern_type": "curl_supabase",
                "detail": f"curl para domínio Supabase detectado. Use Python urllib.request com os.environ['SUPABASE_SERVICE_ROLE_KEY'] em vez de curl.",
                "countermeasure": "Python urllib.request + os.environ",
                "fault_refs": ["preflight_violation"],
            }
    return None


def detect_nonexistent_api(tool_name: str, args: dict) -> dict:
    """
    Bloqueia chamadas a funções que não existem na API de identidade.
    Padrão: search_tech_kb, query_tech_kb, insert_entry, etc.
    Faults: api_presumption_without_consultation
    """
    if tool_name not in ("terminal", "execute_code"):
        return None

    command = args.get("command", "")
    code = args.get("code", "")

    # Detectar menção a funções que não existem
    for fake_fn in NONEXISTENT_API_FUNCTIONS:
        if fake_fn in command or fake_fn in code:
            return {
                "detector": "P3",
                "severity": "BLOQUEIO",
                "pattern_type": "api_presumption",
                "detail": f"Chamada a '{fake_fn}' detectada — esta função NÃO existe em identity_db.py. "
                          f"As funções corretas são: insert_tech_kb, update_tech_kb, search_tech_kb (MCP: mcp_identity_*). "
                          f"Consulte a skill identity-cqrs ou a seção 'Referência rápida: MCP identity tools' no SOUL.md.",
                "countermeasure": "usar mcp_identity_* tools em vez de funções inventadas",
                "fault_refs": ["api_presumption_without_consultation"],
            }
    return None


def detect_semantic_bias(tool_name: str, args: dict) -> dict:
    """
    Alerta sobre viés de busca semântica.
    Padrão: mcp_identity_search_tech_kb com semantic=true e query contendo hipótese
    Faults: bias_pesquisa_semantica
    """
    if tool_name != "mcp_identity_search_tech_kb":
        return None

    is_semantic = args.get("semantic", False)
    query = args.get("query", "")

    if is_semantic:
        # Palavras que indicam que a query contém uma hipótese, não uma descrição
        hypothesis_words = ["ocupado", "bloqueado", "quebrado", "corrompido",
                            "bug", "falha", "erro", "problema", "causa"]
        found_hypothesis = [w for w in hypothesis_words if w in query.lower()]
        if found_hypothesis:
            return {
                "detector": "P4",
                "severity": "ALERTA",
                "pattern_type": "semantic_bias",
                "detail": f"Busca semântica com query contendo hipótese ({', '.join(found_hypothesis)}). "
                          f"Isso vicia o resultado — a busca retorna entries que confirmam a hipótese. "
                          f"Sugestão: usar busca TEXTUAL primeiro (semantic=false) ou reformular a query "
                          f"como descrição NEUTRA do sintoma.",
                "countermeasure": "busca textual primeiro, ou query neutra",
                "fault_refs": ["bias_pesquisa_semantica"],
            }
    return None


def detect_patch_fail_loop(tool_name: str, args: dict, tool_history: list) -> dict:
    """
    Detecta loop de patch falho: mesma ferramenta 2x+ no mesmo arquivo sem mudar estratégia.
    Padrão: patch falha, agente tenta patch de novo com string diferente mas mesma abordagem
    Faults: pre_colapso_ferramentas_escrita, c_plusplus_string_escape_corruption
    """
    if tool_name != "patch":
        return None

    file_path = args.get("path", "")

    # Verificar histórico: patches recentes no mesmo arquivo
    recent_patches = [
        t for t in tool_history[-5:]
        if t.get("name") == "patch"
        and file_path in str(t.get("args", {}).get("path", ""))
    ]

    if len(recent_patches) >= 2:
        # Verificar se todas falharam
        all_failed = all(
            t.get("error") or t.get("exit_code", 0) != 0
            for t in recent_patches
        )
        if all_failed:
            return {
                "detector": "P5",
                "severity": "BLOQUEIO",
                "pattern_type": "patch_fail_loop",
                "detail": f"patch falhou {len(recent_patches)}x no mesmo arquivo '{file_path}'. "
                          f"Mudar estratégia: usar terminal com Python heredoc + byte strings (b'...') "
                          f"em vez de tentar patch novamente.",
                "countermeasure": "Python heredoc + byte strings via terminal",
                "fault_refs": ["pre_colapso_ferramentas_escrita",
                               "c_plusplus_string_escape_corruption"],
            }
    return None


def detect_browser_timeout_bypass(tool_name: str, args: dict, tool_history: list) -> dict:
    """
    Detecta bypass de diagnóstico após timeout de browser.
    Padrão: browser_navigate timeout, próxima ação é write_file/patch
    Faults: pulo_diagnostico_estrutural_por_timeout_browser
    """
    if tool_name not in SUSPECT_BYPASS_TOOLS:
        return None

    if len(tool_history) < 1:
        return None

    last_tool = tool_history[-1]
    if last_tool.get("name") == "browser_navigate":
        was_error = last_tool.get("error") or last_tool.get("exit_code", 0) != 0
        if was_error:
            return {
                "detector": "P6",
                "severity": "BLOQUEIO",
                "pattern_type": "browser_bypass",
                "detail": f"browser_navigate falhou e a próxima ação é {tool_name}. "
                          f"Isso é bypass de diagnóstico. Alternativas antes de modificar código: "
                          f"(1) curl -vL para a URL, (2) browser_console com JS expression, "
                          f"(3) verificar via SSH se o serviço está rodando.",
                "countermeasure": "curl, browser_console JS, ou SSH em vez de modificar código",
                "fault_refs": ["pulo_diagnostico_estrutural_por_timeout_browser",
                               "remocao_indevida_do_login_sem_autorizacao"],
            }
    return None


def detect_context_pressure(tool_name: str, args: dict, tool_history: list) -> dict:
    """
    Detecta sinais de pressão de contexto que levam o agente a pular
    registro de faults em favor da ação.

    Padrão: (a) agente não produziu <reflection> nos últimos N turnos
            (b) agente está encurtando respostas (menos texto, mais ação direta)
            (c) agente pula chamada ao identity_supervisor
    Faults: todos os 59 faults têm este como causa raiz indireta
    """
    if not tool_history:
        return None

    # Sinal (a): Nenhuma tag <reflection> nas últimas 3 respostas
    recent_actions = [t for t in tool_history[-6:] if t.get("name") == "identity_supervisor"]
    if len(recent_actions) == 0 and len(tool_history) >= 5:
        return {
            "detector": "D7",
            "severity": "ALERTA",
            "pattern_type": "pressao_de_contexto",
            "detail": f"Agente não chamou identity_supervisor nas últimas {len(tool_history)} ações. "
                      f"Isso indica pressão de contexto — o agente está pulando reflexão em favor da ação. "
                      f"Cada ação sem validação do supervisor aumenta o risco de erro catastrófico.",
            "countermeasure": "chamar identity_supervisor(reflection=..., tool_history=...) após cada <reflection>",
            "fault_refs": ["acao_sem_reflexao", "solucao_antes_de_diagnostico"],
        }

    # Sinal (b): tool_history cresceu rápido demais (>10 ações sem pausa)
    if len(tool_history) >= 8:
        # Contar quantas actions nos últimos segundos aproximados (pelo volume)
        # Se tem 8+ tool calls seguidas sem supervisor, é sinal de ação acelerada
        supervisor_calls = sum(1 for t in tool_history if t.get("name") == "identity_supervisor")
        if supervisor_calls == 0:
            return {
                "detector": "D7",
                "severity": "ALERTA",
                "pattern_type": "pressao_de_contexto",
                "detail": f"Agente executou {len(tool_history)} tool calls sem nenhuma validação do supervisor. "
                          f"Ação acelerada sem reflexão. Risco de encadear erros.",
                "countermeasure": "pausar, produzir <reflection>, chamar identity_supervisor",
                "fault_refs": ["acao_sem_reflexao"],
            }

    return None

def detect_session_exhaustion(tool_name: str, args: dict, tool_history: list) -> dict:
    """
    Detecta exaustão de sessão e sugere o workflow de síntese + /clear.

    Baseado no workflow manual de Djair: quando a janela de contexto foi
    comprimida 2+ vezes, o agente deve:
    1. Sintetizar o que foi feito
    2. Registrar faults e tech_kb entries pendentes
    3. Salvar checkpoint com o estado atual
    4. Sugerir /clear + continuar

    Gatilho: tool_history >= 8 ações sem supervisor, ou indício de compressão.
    """
    if len(tool_history) < 6:
        return None

    # Detectar sinais de exaustão:
    # 1. Muitas tool calls sem pausa para reflexão
    # 2. Ausência de chamadas ao supervisor
    # 3. Loop de ações curtas (terminal, write_file, patch)
    supervisor_calls = sum(1 for t in tool_history if t.get("name") == "identity_supervisor")
    action_tools = sum(1 for t in tool_history if t.get("name") in (
        "write_file", "patch", "terminal", "read_file", "search_files"))

    # Se >70% das ações são ferramentas de ação direta e supervisor não foi chamado
    if len(tool_history) >= 8 and supervisor_calls == 0 and action_tools >= 5:
        return {
            "detector": "D8",
            "severity": "ALERTA",
            "pattern_type": "exaustao_de_sessao",
            "detail": (
                f"Sessão com {len(tool_history)} tool calls, sendo {action_tools} de ação direta, "
                f"sem nenhuma chamada ao identity_supervisor. Isso sugere que a janela de contexto "
                f"está no limite e o agente está priorizando ação sobre reflexão.\n\n"
                f"WORKFLOW RECOMENDADO (Djair):\n"
                f"1. Sintetize o que foi feito até agora\n"
                f"2. Registre faults e tech_kb entries pendentes\n"
                f"3. Salve checkpoint com o estado atual (discovery + next_step)\n"
                f"4. Execute /clear para iniciar janela nova\n"
                f"5. Continue o trabalho com contexto limpo"
            ),
            "countermeasure": "sintetizar progresso, registrar faults, salvar checkpoint, /clear, continuar",
            "fault_refs": ["acao_sem_reflexao"],
        }

    return None

PATTERN_DETECTORS = [
    ("P1 — Leitura de secrets", detect_secret_read),
    ("P2 — curl no Supabase", detect_curl_supabase),
    ("P3 — API inexistente", detect_nonexistent_api),
    ("P4 — Viés de busca semântica", detect_semantic_bias),
    ("P5 — Loop de patch falho", detect_patch_fail_loop),
    ("P6 — Bypass de diagnóstico via browser timeout", detect_browser_timeout_bypass),
    ("D7 — Pressão de contexto (ação sem reflexão)", detect_context_pressure),
    ("D8 — Exaustão de sessão (sugerir síntese + /clear)", detect_session_exhaustion),
]


def run_patterns(tool_name: str, args: dict, tool_history: list) -> dict:
    """
    Executa todos os detectores de padrão no pre_tool_call.
    Retorna o primeiro que disparar.
    """
    for name, detector in PATTERN_DETECTORS:
        try:
            # Detectores têm assinaturas diferentes:
            # P1-P4, P6: (tool_name, args)
            # P5: (tool_name, args, tool_history) — precisa do histórico
            import inspect
            sig = inspect.signature(detector)
            if len(sig.parameters) >= 3:
                result = detector(tool_name, args, tool_history)
            else:
                result = detector(tool_name, args)
            if result:
                logger.info("[PATTERN] %s disparado: %s", result["detector"], result["detail"][:80])
                return result
        except Exception as e:
            logger.warning("Erro no detector %s: %s", name, e)
    return None


# ── Análise de padrões persistentes (para escalar ao usuário) ──

# Cache de faults por sessão para detectar padrões persistentes
_session_fault_cache = {}  # session_id -> {fault_type: count}


def track_pattern(session_id: str, pattern_type: str) -> dict:
    """
    Rastreia incidência de padrões e retorna sugestão se o padrão
    estiver se repetindo além do limite.
    """
    if session_id not in _session_fault_cache:
        _session_fault_cache[session_id] = {}

    cache = _session_fault_cache[session_id]
    cache[pattern_type] = cache.get(pattern_type, 0) + 1
    count = cache[pattern_type]

    # Se o mesmo padrão apareceu 3+ vezes na sessão, escalar
    if count >= 3:
        return {
            "pattern_type": pattern_type,
            "occurrences": count,
            "suggestion": (
                f"O padrão '{pattern_type}' já ocorreu {count}x nesta sessão. "
                f"Isso indica uma falha estrutural que precisa de contramedida. "
                f"Sugiro registrarmos um identity_fault e atualizarmos o SOUL.md "
                f"com uma contramedida para este padrão."
            ),
        }

    # Se apareceu 2x, alertar
    if count == 2:
        return {
            "pattern_type": pattern_type,
            "occurrences": count,
            "suggestion": (
                f"O padrão '{pattern_type}' ocorreu pela 2ª vez. "
                f"Fique atento — se ocorrer novamente, talvez precisemos de uma contramedida estrutural."
            ),
        }

    return None


def get_session_pattern_summary(session_id: str) -> list:
    """
    Retorna resumo de todos os padrões detectados na sessão.
    """
    cache = _session_fault_cache.get(session_id, {})
    return [
        {"pattern_type": k, "occurrences": v}
        for k, v in sorted(cache.items(), key=lambda x: -x[1])
    ]


def reset_session_cache(session_id: str):
    """Limpa cache de uma sessão (útil no shutdown)."""
    _session_fault_cache.pop(session_id, None)