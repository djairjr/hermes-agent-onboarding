"""
supervisor.py — Handler principal do Identity Supervisor.

Chamado quando o agente explicitamente chama a tool identity_supervisor.
Executa os detectores (regras locais puras) e, se necessario, gera
mensagem <supervisor> via LLM backend configuravel. Fallback para
template fixo se LLM nao responder.

LLM backend configuravel via variaveis de ambiente:
  SUPERVISOR_LLM_URL     (padrao: http://127.0.0.1:8080/v1)
  SUPERVISOR_LLM_MODEL   (padrao: Qwen3.5-4B-Q4_K_M.gguf)
  SUPERVISOR_LLM_API_KEY (opcional)

IMPORTANTE: As chamadas ao LLM (urllib.request.urlopen) e ao identity_db
(subprocess) so acontecem quando o agente CHAMA EXPLICITAMENTE a tool.
Nao acontecem nos hooks automaticos — esses sao puros e sem I/O.
"""

import json
import logging
import os
import time
import urllib.request
from typing import Optional

try:
    from . import detectors
    from . import logger as supervisor_logger
except ImportError:
    import detectors
    import logger as supervisor_logger

logger = logging.getLogger(__name__)

DEFAULT_LLM_URL = "http://127.0.0.1:8080/v1"
DEFAULT_LLM_MODEL = "Qwen3.5-4B-Q4_K_M.gguf"


def _get_llm_config() -> dict:
    url = os.environ.get("SUPERVISOR_LLM_URL") or DEFAULT_LLM_URL
    model = os.environ.get("SUPERVISOR_LLM_MODEL") or DEFAULT_LLM_MODEL
    api_key = os.environ.get("SUPERVISOR_LLM_API_KEY", "")
    is_llamacpp = "/v1" in url
    is_ollama = "/api/generate" in url
    return {
        "url": url,
        "model": model,
        "api_key": api_key,
        "is_llamacpp": is_llamacpp,
        "is_ollama": is_ollama,
    }


def _generate_supervisor_message(detector_result: dict) -> str:
    """Gera mensagem <supervisor> via LLM ou fallback."""
    if detector_result.get("supervisor_message"):
        return detector_result["supervisor_message"]

    llm = _get_llm_config()
    prompt = (
        f"You are the identity_supervisor. You detected:\n"
        f"[{detector_result['detector']} — {detector_result['severity']}]\n"
        f"{detector_result['detail']}\n\n"
        f"Generate a concise <supervisor> message (max 3 sentences) "
        f"instructing the agent to correct the behavior."
    )

    if llm["is_llamacpp"]:
        messages = [
            {"role": "system", "content": "You are the identity_supervisor."},
            {"role": "user", "content": prompt},
        ]
        payload = json.dumps({
            "model": llm["model"],
            "messages": messages,
            "max_tokens": 200,
            "temperature": 0.3,
        }).encode()
        headers = {"Content-Type": "application/json"}
        if llm["api_key"]:
            headers["Authorization"] = f"Bearer {llm['api_key']}"
    elif llm["is_ollama"]:
        payload = json.dumps({
            "model": llm["model"],
            "prompt": prompt,
            "stream": False,
            "options": {"num_predict": 200, "temperature": 0.3}
        }).encode()
        headers = {"Content-Type": "application/json"}
    else:
        messages = [
            {"role": "system", "content": "You are the identity_supervisor."},
            {"role": "user", "content": prompt},
        ]
        payload = json.dumps({
            "model": llm["model"],
            "messages": messages,
            "max_tokens": 200,
            "temperature": 0.3,
        }).encode()
        headers = {"Content-Type": "application/json"}
        if llm["api_key"]:
            headers["Authorization"] = f"Bearer {llm['api_key']}"

    req = urllib.request.Request(llm["url"] + "/chat/completions", data=payload, headers=headers)
    try:
        resp = urllib.request.urlopen(req, timeout=30)
        data = json.loads(resp.read())
        msg = (data.get("choices", [{}])[0]
                   .get("message", {})
                   .get("content", "")).strip()
        if msg:
            return msg
    except Exception as e:
        logger.warning("LLM backend nao respondeu (%s): %s. Usando fallback.", llm["url"], e)

    return (
        f"<supervisor>\n"
        f"{detector_result['detector']}: {detector_result['detail']}\n"
        f"ACTION: Correct this behavior before proceeding.\n"
        f"</supervisor>"
    )


def check_llm_available() -> bool:
    """Verifica se o LLM backend esta acessivel."""
    llm = _get_llm_config()
    if llm["is_llamacpp"]:
        try:
            req = urllib.request.Request(llm["url"] + "/models", method="GET")
            resp = urllib.request.urlopen(req, timeout=5)
            data = json.loads(resp.read())
            models = [m.get("id", m.get("model", "")) for m in data.get("data", [])]
            return any(llm["model"] in m for m in models) or len(models) > 0
        except Exception:
            return False
    elif llm["is_ollama"]:
        try:
            req = urllib.request.Request("http://127.0.0.1:11434/api/tags", method="GET")
            resp = urllib.request.urlopen(req, timeout=5)
            data = json.loads(resp.read())
            models = [m["name"] for m in data.get("models", [])]
            return any(llm["model"] in m for m in models)
        except Exception:
            return False
    else:
        if not llm["api_key"]:
            return False
        try:
            req = urllib.request.Request(
                llm["url"] + "/models", method="GET",
                headers={"Authorization": f"Bearer {llm['api_key']}"}
            )
            urllib.request.urlopen(req, timeout=5)
            return True
        except Exception:
            return False


def run(reflection: str,
        tool_history: Optional[list] = None,
        failed_attempts: Optional[list] = None,
        checkpoint_id: Optional[str] = None,
        session_id: Optional[str] = None) -> str:
    """Ponto de entrada principal. Retorna JSON string."""
    start = time.time()
    tool_history = tool_history or []
    failed_attempts = failed_attempts or []

    llm_config = _get_llm_config()
    result = detectors.run_all(reflection, tool_history, failed_attempts)

    if result:
        supervisor_msg = None
        used_llm = False
        error = None
        try:
            supervisor_msg = _generate_supervisor_message(result)
            used_llm = not result.get("supervisor_message")
        except Exception as e:
            error = str(e)
            supervisor_msg = (
                f"<supervisor>\n"
                f"{result['detector']}: {result['detail']}\n"
                f"ACTION: Correct this behavior before proceeding.\n"
                f"</supervisor>"
            )

        latency = (time.time() - start) * 1000
        supervisor_logger.log_supervisor_run(
            detector=result["detector"],
            severity=result["severity"],
            detail=result["detail"],
            supervisor_message=supervisor_msg,
            used_llm=used_llm,
            latency_ms=latency,
            session_id=session_id,
            checkpoint_id=checkpoint_id,
            error=error,
            model_used=llm_config.get("model"),
            llm_url=llm_config.get("url"),
        )

        return json.dumps({
            "status": "bloqueio" if result["severity"] == "BLOQUEIO" else "alerta",
            "supervisor": supervisor_msg,
            "detector": result["detector"],
            "detail": result["detail"]
        }, ensure_ascii=False)

    latency = (time.time() - start) * 1000
    supervisor_logger.log_supervisor_run(
        detector=None, severity="OK",
        detail="Nenhum padrao de deriva detectado.",
        supervisor_message=None, used_llm=False,
        latency_ms=latency, session_id=session_id,
        checkpoint_id=checkpoint_id,
        model_used=llm_config.get("model"),
        llm_url=llm_config.get("url"),
    )

    return json.dumps({
        "status": "ok",
        "message": "Nenhum padrao de deriva detectado."
    }, ensure_ascii=False)