"""
identity-supervisor v2.0.0 — Plugin Hermes para deteccao de deriva do agente.

Principio: USUARIO > SUPERVISOR > AGENTE.

O supervisor le a COT do agente e percebe quando ele esta a deriva.
Opera simultaneamente ao agente via hooks automaticos.

ARQUITETURA v2.0 (reescrita do zero):
- register() usa ctx.register_tool() e ctx.register_hook() (API correta do Hermes)
- Hooks pre_tool_call e post_tool_call sao PURAMENTE IN-MEMORY: zero I/O,
  zero subprocess, zero acesso a banco, zero acesso a arquivo
- pre_llm_call entrega tag <supervisor> via {context: ...} na user message
  (preserva prompt cache — AGENTS.md sacred)
- on_session_end limpa buffers in-memory
- Tool identity_supervisor (chamada explicita pelo agente) pode fazer I/O:
  chama LLM backend para gerar mensagem, escreve log JSONL
- Sem seeder no register(). Sem subprocess no boot. Sem dependencia de
  PostgreSQL. Plugin funciona num Hermes limpo sem nada extra instalado.

Referencias:
- tech_kb 8c050dd8: Build a Hermes Plugin — Guia Oficial
- tech_kb b2a6ee46: Hermes Plugin Hooks — pre_tool_call, post_tool_call
- tech_kb 21bed417: Bug fix — hooks com assinatura errada (ctx posicional)
- tech_kb 5b2da36a: Terreno Hermes 0.16 + contrato hooks
- tech_kb a910e222: Arquitetura, proposito e funcionamento
"""

import json
import logging
import threading
from typing import Any

from . import supervisor
from . import patterns

logger = logging.getLogger(__name__)

# ── Buffer in-memory para tag <supervisor> via pre_llm_call ─────

_supervisor_buffer: dict = {}
_buffer_lock = threading.Lock()
_SUPERVISOR_BUFFER_MAX = 2000


def _push_supervisor(session_id: str, message: str) -> None:
    if not session_id or not message:
        return
    with _buffer_lock:
        buf = _supervisor_buffer.setdefault(session_id, [])
        if len(message) > 500:
            message = message[:497] + "..."
        buf.append(message)
        total = sum(len(m) for m in buf)
        while total > _SUPERVISOR_BUFFER_MAX and len(buf) > 1:
            buf.pop(0)
            total = sum(len(m) for m in buf)


def _drain_supervisor(session_id: str) -> list:
    if not session_id:
        return []
    with _buffer_lock:
        return _supervisor_buffer.pop(session_id, [])


# ── Historico de tool calls por sessao (in-memory) ─────────

_tool_history: dict = {}
_history_lock = threading.Lock()


def _get_history(session_id: str) -> list:
    with _history_lock:
        if session_id not in _tool_history:
            _tool_history[session_id] = []
        return _tool_history[session_id]


def _append_history(session_id: str, tool_name: str, args: dict,
                    error: str = None, exit_code: int = 0):
    with _history_lock:
        hist = _get_history(session_id)
        hist.append({
            "name": tool_name,
            "args": args,
            "error": error,
            "exit_code": exit_code,
        })
        if len(hist) > 20:
            _tool_history[session_id] = hist[-20:]


# ── Whitelist: tools que NUNCA sao bloqueadas ──────────────

WHITELIST_TOOLS = {
    "read_file", "search_files", "terminal", "execute_code",
    "session_search", "skill_view", "skill_manage", "skills_list",
    "config_get", "config_set", "browser_navigate", "browser_snapshot",
    "browser_click", "browser_type", "browser_console", "browser_vision",
    "browser_scroll", "browser_back", "browser_press", "browser_get_images",
    "web_search", "web_extract", "todo", "memory", "clarify",
    "vision_analyze", "text_to_speech", "delegate_task", "process",
    "patch", "write_file", "read_file",
    "identity_supervisor",
}


def _is_whitelisted(tool_name: str) -> bool:
    if tool_name in WHITELIST_TOOLS:
        return True
    if tool_name.startswith("mcp_identity_"):
        return True
    if tool_name.startswith("mcp_"):
        return True
    if tool_name.startswith("ha_"):
        return True
    return False


# ── Schema da tool ────────────────────────────────────────

SCHEMA = {
    "name": "identity_supervisor",
    "description": (
        "Valida o <reflection> do agente contra padroes de deriva conhecidos. "
        "Chame APOS produzir um <reflection>, ANTES de executar a acao. "
        "Retorna <supervisor> se detectar deriva, ou OK se o diagnostico esta limpo."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "reflection": {
                "type": "string",
                "description": "Conteudo completo da tag <reflection> do agente"
            },
            "tool_history": {
                "type": "array",
                "items": {"type": "object"},
                "description": "Ultimas 5 tool calls com resultados (opcional, auto-preenchido do buffer in-memory)"
            },
            "failed_attempts": {
                "type": "array",
                "items": {"type": "object"},
                "description": "Lista de failed_attempts do checkpoint atual (opcional, buscar via mcp_identity_get_failed_attempts)"
            },
            "checkpoint_id": {
                "type": "string",
                "description": "UUID do checkpoint pendente atual (opcional)"
            }
        },
        "required": ["reflection"]
    }
}


# ── Handler da tool ───────────────────────────────────────

def _handle_tool(args: dict, **kw) -> str:
    session_id = kw.get("session_id", "")
    # Se o agente não passar tool_history nos args, usar o buffer in-memory
    tool_history = args.get("tool_history")
    if not tool_history and session_id:
        tool_history = _get_history(session_id)
    return supervisor.run(
        reflection=args.get("reflection", ""),
        tool_history=tool_history or [],
        failed_attempts=args.get("failed_attempts", []),
        checkpoint_id=args.get("checkpoint_id"),
        session_id=session_id,
    )


# ── Hooks (PURAMENTE IN-MEMORY — ZERO I/O) ────────────────

def _on_pre_tool_call(*, tool_name: str = "", args: Any = None,
                      session_id: str = "", task_id: str = "",
                      tool_call_id: str = "", **kw):
    """
    Hook pre_tool_call: executado ANTES de cada tool call.

    PURAMENTE IN-MEMORY. Zero I/O. Zero subprocess. Zero acesso a banco.
    Retorna {"action":"block","message":...} para bloquear, ou None para permitir.

    1. Se tool esta na whitelist -> permite (retorna None)
    2. Executa detectores de padrao (patterns.py) — puramente in-memory
    3. Se detectar padrao -> bloqueia e empurra mensagem para buffer
    """
    if not session_id:
        return None

    if _is_whitelisted(tool_name):
        return None

    tool_history = _get_history(session_id)
    pattern_result = patterns.run_patterns(tool_name, args or {}, tool_history)
    if pattern_result:
        track = patterns.track_pattern(session_id, pattern_result["pattern_type"])

        escalation = ""
        if track and track.get("occurrences", 0) >= 3:
            escalation = f"\n\n{track['suggestion']}"

        message = (
            f"Acao '{tool_name}' bloqueada pelo identity_supervisor.\n"
            f"Detector: {pattern_result['detector']} ({pattern_result['pattern_type']})\n"
            f"Motivo: {pattern_result['detail']}\n"
            f"Caminho correto: {pattern_result['countermeasure']}"
            f"{escalation}"
        )

        _push_supervisor(session_id, message)

        # Contrato correto do Hermes 0.16 (plugins.py:1860):
        # return dict com action:block, NUNCA raise RuntimeError
        return {"action": "block", "message": message}

    return None


def _on_post_tool_call(*, tool_name: str = "", args: Any = None,
                       result: Any = None, session_id: str = "",
                       task_id: str = "", tool_call_id: str = "",
                       **kw) -> None:
    """
    Hook post_tool_call: executado APOS cada tool call.

    PURAMENTE IN-MEMORY. Zero I/O. Zero subprocess. Zero acesso a banco.
    Apenas registra no historico in-memory e verifica padroes persistentes.
    """
    if not session_id:
        return

    error = None
    try:
        result_data = json.loads(result) if isinstance(result, str) else {}
        if result_data.get("error"):
            error = str(result_data["error"])[:200]
    except (json.JSONDecodeError, Exception):
        pass

    _append_history(session_id, tool_name, args, error=error)

    # Verificar padroes persistentes (in-memory)
    summary = patterns.get_session_pattern_summary(session_id)
    persistent = [s for s in summary if s["occurrences"] >= 3]
    if persistent:
        logger.warning(
            "[SUPERVISOR] Padroes persistentes na sessao %s: %s",
            session_id,
            ", ".join(f"{p['pattern_type']} ({p['occurrences']}x)" for p in persistent)
        )


# ── Hook pre_llm_call: entrega tag <supervisor> ───────────

def _on_pre_llm_call(*, session_id: str = "", **kw):
    """
    Entrega tag <supervisor> via pre_llm_call.

    Retorna {"context": "<supervisor>...</supervisor>"} que e injetado
    na user message (NAO no system prompt — preserva prompt cache).
    Contexto e efemero — nao persiste no session DB.
    """
    if not session_id:
        return None
    msgs = _drain_supervisor(session_id)
    if not msgs:
        return None
    body = "\n\n".join(f"<supervisor>{m}</supervisor>" for m in msgs)
    return {"context": body}


# ── Hook on_session_end: limpeza ──────────────────────────

def _on_session_end(*, session_id: str = "", **kw) -> None:
    """Limpa buffers in-memory ao fim da sessao."""
    if session_id:
        with _buffer_lock:
            _supervisor_buffer.pop(session_id, None)
        with _history_lock:
            _tool_history.pop(session_id, None)
        patterns.reset_session_cache(session_id)


# ── Register ──────────────────────────────────────────────

def register(ctx) -> None:
    """
    Registra a tool e os hooks no Hermes.

    Usa a API correta do PluginContext:
    - ctx.register_tool() em vez de registry.register() direto
    - ctx.register_hook() para hooks automaticos

    SEM subprocess. SEM seeder. SEM I/O. SEM dependencia de PostgreSQL.
    Plugin funciona num Hermes limpo sem nada extra instalado.
    """
    # 1. Registra a tool (chamada explicita pelo agente)
    ctx.register_tool(
        name="identity_supervisor",
        toolset="supervisor",
        schema=SCHEMA,
        handler=_handle_tool,
        check_fn=supervisor.check_llm_available,
        requires_env=[],
        emoji="shield",
    )

    # 2. Registra hooks automaticos
    ctx.register_hook("pre_tool_call", _on_pre_tool_call)
    ctx.register_hook("post_tool_call", _on_post_tool_call)
    ctx.register_hook("pre_llm_call", _on_pre_llm_call)
    ctx.register_hook("on_session_end", _on_session_end)

    logger.info(
        "Plugin Identity Supervisor v2.0 registrado: "
        "tool + hooks pre_tool_call + post_tool_call + pre_llm_call + on_session_end"
    )