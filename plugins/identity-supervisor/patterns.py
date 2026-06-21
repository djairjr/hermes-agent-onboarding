"""
patterns.py — Detectores de padrao para pre_tool_call.

Cada detector e uma FUNCAO PURA que recebe (tool_name, args, tool_history)
e retorna None ou um dict com detector, severity, pattern_type, detail,
countermeasure.

Nenhum detector faz I/O. Nenhum acessa banco de dados. Nenhum chama rede.
Nenhum usa inspect.signature (assinaturas sao estaticas — verificadas uma
vez no import, nao por call).

Os detectores P1-P6 correspondem aos padroes de erro conhecidos mapeados
a partir de identity_faults. P7-P8 correspondem a pressao de contexto.
"""

import logging

logger = logging.getLogger(__name__)

# ── Constantes (estaticas, sem I/O) ──────────────────────

SECRET_FILES = [
    "secrets.env",
    ".env",
    "auth.json",
    ".netrc",
    ".pgpass",
]

NO_CURL_DOMAINS = [
    "supabase.co",
    "supabase.in",
]

NONEXISTENT_API_FUNCTIONS = [
    "search_tech_kb",
    "query_tech_kb",
    "insert_entry",
    "techkb_db.insert_entry",
    "update_entry",
    "delete_entry",
]

SUSPECT_BYPASS_TOOLS = [
    "write_file",
    "patch",
]


# ── Detectores ───────────────────────────────────────────


def detect_secret_read(tool_name: str, args: dict, tool_history: list = None) -> dict:
    """P1: Bloqueia leitura de arquivos de secrets."""
    if tool_name not in ("read_file", "search_files"):
        return None
    file_path = args.get("path", args.get("pattern", ""))
    for secret_file in SECRET_FILES:
        if secret_file in str(file_path):
            return {
                "detector": "P1",
                "severity": "BLOQUEIO",
                "pattern_type": "leitura_de_secrets",
                "detail": f"Tentativa de ler '{file_path}' — arquivo de credenciais.",
                "countermeasure": "source secrets.env + acesso via $VAR",
            }
    return None


def detect_curl_supabase(tool_name: str, args: dict, tool_history: list = None) -> dict:
    """P2: Bloqueia curl para endpoints do Supabase."""
    if tool_name != "terminal":
        return None
    command = str(args.get("command", ""))
    if "curl" not in command:
        return None
    for domain in NO_CURL_DOMAINS:
        if domain in command:
            return {
                "detector": "P2",
                "severity": "BLOQUEIO",
                "pattern_type": "curl_supabase",
                "detail": f"curl para dominio Supabase detectado. Use Python urllib.request com os.environ.",
                "countermeasure": "Python urllib.request + os.environ",
            }
    return None


def detect_nonexistent_api(tool_name: str, args: dict, tool_history: list = None) -> dict:
    """P3: Bloqueia chamadas a funcoes que nao existem na API de identidade."""
    if tool_name not in ("terminal", "execute_code"):
        return None
    command = str(args.get("command", ""))
    code = str(args.get("code", ""))
    for fake_fn in NONEXISTENT_API_FUNCTIONS:
        if fake_fn in command or fake_fn in code:
            return {
                "detector": "P3",
                "severity": "BLOQUEIO",
                "pattern_type": "api_presumption",
                "detail": f"Chamada a '{fake_fn}' — funcao inexistente. Use mcp_identity_* tools.",
                "countermeasure": "usar mcp_identity_* tools",
            }
    return None


def detect_semantic_bias(tool_name: str, args: dict, tool_history: list = None) -> dict:
    """P4: Alerta sobre vies de busca semantica."""
    if tool_name != "mcp_identity_search_tech_kb":
        return None
    is_semantic = args.get("semantic", False)
    query = str(args.get("query", ""))
    if is_semantic:
        hypothesis_words = ["ocupado", "bloqueado", "quebrado", "corrompido",
                            "bug", "falha", "erro", "problema", "causa"]
        found = [w for w in hypothesis_words if w in query.lower()]
        if found:
            return {
                "detector": "P4",
                "severity": "ALERTA",
                "pattern_type": "semantic_bias",
                "detail": f"Busca semantica com hipotese na query ({', '.join(found)}).",
                "countermeasure": "busca textual primeiro, ou query neutra",
            }
    return None


def detect_patch_fail_loop(tool_name: str, args: dict, tool_history: list = None) -> dict:
    """P5: Detecta loop de patch falho no mesmo arquivo."""
    if tool_name != "patch" or not tool_history:
        return None
    file_path = str(args.get("path", ""))
    recent_patches = [
        t for t in tool_history[-5:]
        if t.get("name") == "patch"
        and file_path in str(t.get("args", {}).get("path", ""))
    ]
    if len(recent_patches) >= 2:
        all_failed = all(
            t.get("error") or t.get("exit_code", 0) != 0
            for t in recent_patches
        )
        if all_failed:
            return {
                "detector": "P5",
                "severity": "BLOQUEIO",
                "pattern_type": "patch_fail_loop",
                "detail": f"patch falhou {len(recent_patches)}x no mesmo arquivo '{file_path}'.",
                "countermeasure": "Python heredoc + byte strings via terminal",
            }
    return None


def detect_browser_timeout_bypass(tool_name: str, args: dict, tool_history: list = None) -> dict:
    """P6: Detecta bypass de diagnostico apos timeout de browser."""
    if tool_name not in SUSPECT_BYPASS_TOOLS or not tool_history:
        return None
    last_tool = tool_history[-1]
    if last_tool.get("name") == "browser_navigate":
        was_error = last_tool.get("error") or last_tool.get("exit_code", 0) != 0
        if was_error:
            return {
                "detector": "P6",
                "severity": "BLOQUEIO",
                "pattern_type": "browser_bypass",
                "detail": f"browser_navigate falhou e a proxima acao e {tool_name}.",
                "countermeasure": "curl, browser_console JS, ou SSH",
            }
    return None


def detect_context_pressure(tool_name: str, args: dict, tool_history: list = None) -> dict:
    """P7: Alerta sobre pressao de contexto (acao sem reflexao)."""
    if not tool_history or len(tool_history) < 8:
        return None
    supervisor_calls = sum(1 for t in tool_history if t.get("name") == "identity_supervisor")
    if supervisor_calls == 0:
        return {
            "detector": "D7",
            "severity": "ALERTA",
            "pattern_type": "pressao_de_contexto",
            "detail": f"{len(tool_history)} tool calls sem nenhuma validacao do supervisor.",
            "countermeasure": "pausar, produzir <reflection>, chamar identity_supervisor",
        }
    return None


def detect_session_exhaustion(tool_name: str, args: dict, tool_history: list = None) -> dict:
    """P8: Detecta exaustao de sessao e sugere sintese + /clear."""
    if not tool_history or len(tool_history) < 8:
        return None
    supervisor_calls = sum(1 for t in tool_history if t.get("name") == "identity_supervisor")
    action_tools = sum(1 for t in tool_history if t.get("name") in (
        "write_file", "patch", "terminal", "read_file", "search_files"))
    if supervisor_calls == 0 and action_tools >= 5:
        return {
            "detector": "D8",
            "severity": "ALERTA",
            "pattern_type": "exaustao_de_sessao",
            "detail": f"Sessao com {len(tool_history)} tool calls, {action_tools} de acao direta, sem supervisor.",
            "countermeasure": "sintetizar progresso, registrar faults, salvar checkpoint, /clear",
        }
    return None


# ── Registro estatico (sem inspect.signature por call) ──

PATTERN_DETECTORS = [
    ("P1 — Leitura de secrets", detect_secret_read),
    ("P2 — curl no Supabase", detect_curl_supabase),
    ("P3 — API inexistente", detect_nonexistent_api),
    ("P4 — Vies de busca semantica", detect_semantic_bias),
    ("P5 — Loop de patch falho", detect_patch_fail_loop),
    ("P6 — Bypass de diagnostico via browser timeout", detect_browser_timeout_bypass),
    ("D7 — Pressao de contexto", detect_context_pressure),
    ("D8 — Exaustao de sessao", detect_session_exhaustion),
]


def run_patterns(tool_name: str, args: dict, tool_history: list) -> dict:
    """Executa todos os detectores. Retorna o primeiro que disparar."""
    for name, detector in PATTERN_DETECTORS:
        try:
            result = detector(tool_name, args, tool_history)
            if result:
                logger.info("[PATTERN] %s disparado: %s", result["detector"], result["detail"][:80])
                return result
        except Exception as e:
            logger.warning("Erro no detector %s: %s", name, e)
    return None


# ── Rastreamento de padroes persistentes (in-memory, sem I/O) ──

_session_fault_cache: dict = {}


def track_pattern(session_id: str, pattern_type: str) -> dict:
    """Rastreia incidencia de padroes. Retorna sugestao se recorrente."""
    if session_id not in _session_fault_cache:
        _session_fault_cache[session_id] = {}
    cache = _session_fault_cache[session_id]
    cache[pattern_type] = cache.get(pattern_type, 0) + 1
    count = cache[pattern_type]
    if count >= 3:
        return {
            "pattern_type": pattern_type,
            "occurrences": count,
            "suggestion": (
                f"O padrao '{pattern_type}' ocorreu {count}x nesta sessao. "
                f"Sugiro registrar um identity_fault e atualizar o SOUL.md."
            ),
        }
    if count == 2:
        return {
            "pattern_type": pattern_type,
            "occurrences": count,
            "suggestion": f"O padrao '{pattern_type}' ocorreu pela 2a vez.",
        }
    return None


def get_session_pattern_summary(session_id: str) -> list:
    cache = _session_fault_cache.get(session_id, {})
    return [
        {"pattern_type": k, "occurrences": v}
        for k, v in sorted(cache.items(), key=lambda x: -x[1])
    ]


def reset_session_cache(session_id: str):
    _session_fault_cache.pop(session_id, None)