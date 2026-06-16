"""
logger.py — Camada de logs estruturados do Identity Supervisor.

Registra cada execução em JSONL + console.
Idioma: detectado do locale do sistema.
"""

import json
import logging
import os
from datetime import datetime
from typing import Optional

logger = logging.getLogger(__name__)

LOG_DIR = os.path.expanduser("~/.hermes/logs")
LOG_FILE = os.path.join(LOG_DIR, "identity_supervisor.jsonl")


def _ensure_log_dir():
    os.makedirs(LOG_DIR, exist_ok=True)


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
):
    _ensure_log_dir()
    entry = {
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "event": "supervisor_run",
        "detector": detector,
        "severity": severity,
        "detail": detail,
        "used_llm": used_llm,
        "latency_ms": round(latency_ms, 1),
        "session_id": session_id,
        "checkpoint_id": checkpoint_id,
        "error": error,
    }
    try:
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
    else:
        logger.info("[SUPERVISOR] OK — Nenhum padrão de deriva detectado.")


def get_recent_logs(limit: int = 20) -> list:
    _ensure_log_dir()
    if not os.path.exists(LOG_FILE):
        return []
    logs = []
    try:
        with open(LOG_FILE, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        logs.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
    except Exception:
        return []
    return logs[-limit:]


def get_stats() -> dict:
    logs = get_recent_logs(1000)
    total = len(logs)
    bloqueios = sum(1 for l in logs if l.get("severity") == "BLOQUEIO")
    alertas = sum(1 for l in logs if l.get("severity") == "ALERTA")
    llm_usages = sum(1 for l in logs if l.get("used_llm"))
    return {
        "total_execucoes": total,
        "bloqueios": bloqueios,
        "alertas": alertas,
        "usou_llm": llm_usages,
        "usou_fallback": total - llm_usages,
        "ultimo_log": logs[-1] if logs else None,
    }
