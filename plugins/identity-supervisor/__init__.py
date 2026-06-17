"""
identity-supervisor — Plugin Hermes para detecção de deriva do agente.

Combina:
1. Tool explícita: identity_supervisor(reflection, tool_history, checkpoint_id)
   — chamada pelo agente após cada <reflection>
2. Hook pre_tool_call: (a) executa detectores de padrão (patterns.py)
                        (b) bloqueia tool call se <supervisor> não lido
3. Hook post_tool_call: registra falhas + rastreia padrões persistentes
                        + AUTO-REGISTRA faults e tech_kb entries
4. Auto-seed: na inicialização, sementeia faults canônicos no identity_db

Hierarquia: USUÁRIO > SUPERVISOR > AGENTE
"""

import json
import logging
import re
import threading
from typing import Any

from tools.registry import registry

from . import supervisor
from . import logger as supervisor_logger
from . import patterns
from . import seeder

logger = logging.getLogger(__name__)

# ── Histórico de tool calls por sessão (para detectores de padrão) ──

_tool_history: dict = {}
_history_lock = threading.Lock()


def _get_history(session_id: str) -> list:
    with _history_lock:
        if session_id not in _tool_history:
            _tool_history[session_id] = []
        return _tool_history[session_id]


def _append_history(session_id: str, tool_name: str, args: dict, error: str = None, exit_code: int = 0):
    with _history_lock:
        hist = _get_history(session_id)
        hist.append({
            "name": tool_name,
            "args": args,
            "error": error,
            "exit_code": exit_code,
        })
        # Manter apenas últimas 20 chamadas
        if len(hist) > 20:
            _tool_history[session_id] = hist[-20:]


# ── Schema da tool ─────────────────────────────────────

SCHEMA = {
    "name": "identity_supervisor",
    "description": "Valida o <reflection> do agente contra padrões de deriva "
                   "conhecidos. Chame APÓS produzir um <reflection>, ANTES de "
                   "executar a ação. Retorna <supervisor> se detectar deriva, "
                   "ou OK se o diagnóstico está limpo.",
    "parameters": {
        "type": "object",
        "properties": {
            "reflection": {
                "type": "string",
                "description": "Conteúdo completo da tag <reflection> do agente"
            },
            "tool_history": {
                "type": "array",
                "items": {"type": "object"},
                "description": "Últimas 5 tool calls com resultados (opcional)"
            },
            "checkpoint_id": {
                "type": "string",
                "description": "UUID do checkpoint pendente atual (opcional)"
            }
        },
        "required": ["reflection"]
    }
}


# ── Handler da tool ────────────────────────────────────

def _handle_tool(args: dict, **kw) -> str:
    """Handler chamado pelo registry quando o agente chama identity_supervisor."""
    return supervisor.run(
        reflection=args.get("reflection", ""),
        tool_history=args.get("tool_history", []),
        checkpoint_id=args.get("checkpoint_id"),
        session_id=kw.get("session_id"),
    )


# ── Hooks ───────────────────────────────────────────────

def _on_pre_tool_call(*, tool_name: str = "", args: Any = None,
                      session_id: str = "", task_id: str = "",
                      tool_call_id: str = "", **kw) -> None:
    """
    Hook pre_tool_call: executado ANTES de cada tool call.

    1. Executa detectores de padrão (patterns.py) — bloqueia erros conhecidos
    2. Verifica se há tag <supervisor> não processada na sessão
    3. Rastreia histórico para detectar loops
    """
    if not session_id:
        return

    # ── PASSO 1: Detectar padrões de erro conhecidos ──
    tool_history = _get_history(session_id)
    pattern_result = patterns.run_patterns(tool_name, args, tool_history)
    if pattern_result:
        # Rastrear padrão
        track = patterns.track_pattern(session_id, pattern_result["pattern_type"])

        # Log
        supervisor_logger.log_supervisor_run(
            detector=pattern_result["detector"],
            severity=pattern_result["severity"],
            detail=pattern_result["detail"],
            supervisor_message=None,
            used_llm=False,
            latency_ms=0,
            session_id=session_id,
            error=None,
        )

        # Se tem sugestão de escalonamento, incluir
        escalation = ""
        if track and track.get("occurrences", 0) >= 3:
            escalation = f"\n\n{track['suggestion']}"

        raise RuntimeError(
            f"SUPERVISOR_BLOCK: Ação '{tool_name}' bloqueada pelo identity_supervisor.\n"
            f"Detector: {pattern_result['detector']} ({pattern_result['pattern_type']})\n"
            f"Motivo: {pattern_result['detail']}\n"
            f"Caminho correto: {pattern_result['countermeasure']}"
            f"{escalation}"
        )

    # ── PASSO 2: Verificar <supervisor> não lido ──
    import sqlite3
    import os
    db_path = os.path.expanduser("~/.hermes/sessions/state.db")
    if not os.path.exists(db_path):
        return

    try:
        conn = sqlite3.connect(db_path)
        c = conn.cursor()
        c.execute("""
            SELECT content FROM messages
            WHERE session_id = ? AND role = 'system'
            AND content LIKE '%<supervisor>%'
            ORDER BY id DESC LIMIT 1
        """, (session_id,))
        row = c.fetchone()
        conn.close()

        if row:
            m = re.search(r'<supervisor>(.*?)</supervisor>', row[0], re.DOTALL)
            if m:
                raise RuntimeError(
                    f"SUPERVISOR_BLOCK: Ação '{tool_name}' bloqueada pelo "
                    f"identity_supervisor. Processe a tag <supervisor> primeiro.\n"
                    f"{m.group(1).strip()}"
                )
    except RuntimeError:
        raise
    except Exception as e:
        logger.warning("Erro no hook pre_tool_call: %s", e)


def _on_post_tool_call(*, tool_name: str = "", args: Any = None,
                       result: Any = None, session_id: str = "",
                       task_id: str = "", tool_call_id: str = "",
                       **kw) -> None:
    """
    Hook post_tool_call: executado APÓS cada tool call.

    1. Registra no histórico da sessão
    2. Se falhou, registra em failed_attempts do checkpoint pendente
    3. Verifica padrões persistentes (para escalar ao usuário)
    """
    if not session_id:
        return

    # ── PASSO 1: Histórico ──
    error = None
    exit_code = 0
    try:
        result_data = json.loads(result) if isinstance(result, str) else {}
        if result_data.get("error"):
            error = str(result_data["error"])[:200]
    except (json.JSONDecodeError, Exception):
        pass

    _append_history(session_id, tool_name, args, error=error)

    # ── PASSO 2: Registrar falha no identity_db ──
    if error:
        import subprocess
        import sys
        import os
        script = os.path.expanduser("~/.hermes/scripts/identity_db.py")
        subprocess.Popen(
            [sys.executable, script, "record-failed-attempt",
             session_id, tool_name, error],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )

    # ── PASSO 3: Auto-registrar fault se padrão detectado ──
    pattern_result = patterns.run_patterns(tool_name, args, _get_history(session_id))
    if pattern_result:
        seeder.auto_register_fault(
            pattern_type=pattern_result["pattern_type"],
            tool_name=tool_name,
            detail=pattern_result["detail"],
            countermeasure=pattern_result["countermeasure"],
        )
        seeder.auto_register_tech_kb(
            title=f"Lição: {pattern_result['pattern_type']}",
            synthesis=pattern_result['detail'],
            tags=[pattern_result["pattern_type"], "auto-registrado"],
        )

    # ── PASSO 4: Verificar padrões persistentes ──
    # Se alguma ferramenta falhou repetidamente, escalar
    summary = patterns.get_session_pattern_summary(session_id)
    persistent = [s for s in summary if s["occurrences"] >= 3]
    if persistent:
        logger.warning(
            "[SUPERVISOR] Padrões persistentes detectados na sessão %s: %s",
            session_id,
            ", ".join(f"{p['pattern_type']} ({p['occurrences']}x)" for p in persistent)
        )


# ── Register ────────────────────────────────────────────

def register(ctx) -> None:
    """Registra a tool e os hooks no Hermes."""

    # 0. Sementear faults canônicos (se não existirem ainda)
    seeder.seed_canonical_faults()

    # 1. Registra a tool (chamada explícita pelo agente)
    registry.register(
        name="identity_supervisor",
        toolset="supervisor",
        schema=SCHEMA,
        handler=_handle_tool,
        check_fn=supervisor.check_llm_available,
        requires_env=[],
        emoji="🛡️",
    )

    # 2. Registra hooks automáticos
    ctx.register_hook("pre_tool_call", _on_pre_tool_call)
    ctx.register_hook("post_tool_call", _on_post_tool_call)

    logger.info("Plugin Identity Supervisor registrado: tool + hooks pre/post tool_call + patterns")