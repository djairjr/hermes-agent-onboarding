"""
logger.py — Camada de logs estruturados do Identity Supervisor.

Registra cada execução em JSONL. Tudo envolvido em try/except —
falha de log NUNCA pode quebrar o hook ou o handler.

Diferente da v1, NÃO faz I/O síncrono dentro de hooks. O logging
estruturado só acontece quando a tool identity_supervisor é chamada
explicitamente pelo agente, não em cada hook automático.
"""

import json
import logging
import os
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger(__name__)

LOG_DIR = os.path.expanduser("~/.hermes/logs")
LOG_FILE = os.path.join(LOG_DIR, "identity_supervisor.jsonl")


def log_supervisor_run(
    detector: Optional[str],
    severity: Optional[str],
    detail: Optional[str],
    supervisor_message: Optional[str],
    used_llm: bool,
    latency_ms: float,
    session_id: Optional[str] = None,
    checkpoint_id: Optional[str] = None,
    error: Optional[str] = None,
    model_used: Optional[str] = None,
    llm_url: Optional[str] = None,
):
    """Registra uma execução do supervisor em JSONL."""
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event": "supervisor_run",
        "detector": detector,
        "severity": severity,
        "detail": detail,
        "supervisor_message": supervisor_message,
        "used_llm": used_llm,
        "latency_ms": round(latency_ms, 1),
        "session_id": session_id,
        "checkpoint_id": checkpoint_id,
        "error": error,
        "model_used": model_used,
        "llm_url": llm_url,
    }
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception as e:
        logger.warning("Erro ao escrever log do supervisor: %s", e)

    if error:
        logger.error("[SUPERVISOR] Erro: %s", error)
    elif severity == "BLOQUEIO":
        logger.warning("[SUPERVISOR] BLOQUEIO — %s: %s", detector, detail)
    elif severity == "ALERTA":
        logger.warning("[SUPERVISOR] ALERTA — %s: %s", detector, detail)
    elif severity == "OK":
        logger.info("[SUPERVISOR] OK — Nenhum padrão detectado.")