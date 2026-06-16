"""
supervisor.py — Handler principal do Identity Supervisor.

Chama os 6 detectores (regras locais) e, se necessário, gera mensagem
<supervisor> via LLM backend configurável. Fallback para template fixo.

LLM backend padrão: Ollama local (gemma3:12b) — zero custo, privacidade total.
LLM backend alternativo: qualquer API compatível com OpenAI Chat Completions.
Configurável via variáveis de ambiente:
  SUPERVISOR_LLM_URL
  SUPERVISOR_LLM_MODEL
  SUPERVISOR_LLM_API_KEY
"""

import json
import logging
import os
import subprocess
import sys
import time
import urllib.request
from typing import Optional

try:
    from . import detectors
    from . import logger as supervisor_logger
except ImportError:
    # Fallback para execução direta (testes)
    import detectors
    import logger as supervisor_logger

logger = logging.getLogger(__name__)

# ── Configuração do LLM backend ─────────────────────────

DEFAULT_LLM_URL = "http://127.0.0.1:11434/api/generate"
DEFAULT_LLM_MODEL = "gemma3:12b"

IDENTITY_DB_SCRIPT = os.path.expanduser("~/.hermes/scripts/identity_db.py")


def _get_llm_config() -> dict:
    """
    Retorna configuração do LLM backend.
    Prioridade: env vars > padrão Ollama.
    """
    url = os.environ.get("SUPERVISOR_LLM_URL") or DEFAULT_LLM_URL
    model = os.environ.get("SUPERVISOR_LLM_MODEL") or DEFAULT_LLM_MODEL
    api_key = os.environ.get("SUPERVISOR_LLM_API_KEY", "")

    is_ollama = "/api/generate" in url

    return {
        "url": url,
        "model": model,
        "api_key": api_key,
        "is_ollama": is_ollama,
    }


def _get_failed_attempts(checkpoint_id: str = None) -> list:
    """Busca failed_attempts de checkpoints pendentes via identity_db.py."""
    try:
        if checkpoint_id:
            cmd = [sys.executable, IDENTITY_DB_SCRIPT,
                   "get-failed-attempts", checkpoint_id]
        else:
            cmd = [sys.executable, IDENTITY_DB_SCRIPT,
                   "get-failed-attempts", "--territory", ""]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        return json.loads(result.stdout) if result.stdout.strip() else []
    except Exception as e:
        logger.warning("Erro ao buscar failed_attempts: %s", e)
        return []


def _generate_supervisor_message(detector_result: dict) -> str:
    """
    Gera mensagem <supervisor> via LLM backend configurável.
    Fallback para template fixo se LLM não responder.
    """
    llm = _get_llm_config()

    prompt = (
        f"You are the identity_supervisor, a guardian that monitors drift patterns "
        f"in AI agents. You detected the following pattern:\n\n"
        f"[{detector_result['detector']} — {detector_result['severity']}]\n"
        f"{detector_result['detail']}\n\n"
        f"Generate a concise <supervisor> message (max 3 sentences), in the same "
        f"language as the user's messages, instructing the agent to correct the "
        f"behavior. Start with <supervisor> and end with </supervisor>."
    )

    if llm["is_ollama"]:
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
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {llm['api_key']}",
        }

    req = urllib.request.Request(llm["url"], data=payload, headers=headers)
    try:
        resp = urllib.request.urlopen(req, timeout=30)
        data = json.loads(resp.read())

        if llm["is_ollama"]:
            msg = data.get("response", "").strip()
        else:
            msg = (data.get("choices", [{}])[0]
                       .get("message", {})
                       .get("content", "")).strip()

        if msg:
            return msg
    except Exception as e:
        logger.warning("LLM backend não respondeu (%s): %s. Usando fallback.", llm["url"], e)

    # Fallback: template fixo (locale do sistema ou inglês)
    import locale
    lang = locale.getlocale()[0] or "en_US"
    if lang.startswith("pt"):
        return (
            f"<supervisor>\n"
            f"{detector_result['detector']}: {detector_result['detail']}\n"
            f"AÇÃO: Corrija este comportamento antes de prosseguir.\n"
            f"</supervisor>"
        )
    else:
        return (
            f"<supervisor>\n"
            f"{detector_result['detector']}: {detector_result['detail']}\n"
            f"ACTION: Correct this behavior before proceeding.\n"
            f"</supervisor>"
        )


def check_llm_available() -> bool:
    """
    Verifica se o LLM backend configurado está acessível.
    Para Ollama: verifica se o modelo existe.
    Para OpenAI-compatible: verifica se URL e API key estão configurados.
    """
    llm = _get_llm_config()

    if llm["is_ollama"]:
        try:
            req = urllib.request.Request(
                "http://127.0.0.1:11434/api/tags",
                method="GET"
            )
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
                llm["url"], method="GET",
                headers={"Authorization": f"Bearer {llm['api_key']}"}
            )
            urllib.request.urlopen(req, timeout=5)
            return True
        except urllib.request.HTTPError as e:
            return e.code in (404, 405, 401, 403)
        except Exception:
            return False


def run(reflection: str,
        tool_history: Optional[list] = None,
        checkpoint_id: Optional[str] = None,
        session_id: Optional[str] = None) -> str:
    """
    Ponto de entrada principal.

    Args:
        reflection: Conteúdo da tag <reflection> do agente.
        tool_history: Últimas tool calls (opcional).
        checkpoint_id: UUID do checkpoint pendente (opcional).
        session_id: ID da sessão (opcional, para logs).

    Returns:
        JSON string com status, supervisor message, detector, detail.
    """
    start = time.time()
    tool_history = tool_history or []
    failed_attempts = _get_failed_attempts(checkpoint_id)

    result = detectors.run_all(reflection, tool_history, failed_attempts)

    if result:
        supervisor_msg = None
        used_llm = False
        error = None
        try:
            supervisor_msg = _generate_supervisor_message(result)
            used_llm = not supervisor_msg.startswith(
                f"<supervisor>\n{result['detector']}"
            )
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
        )

        return json.dumps({
            "status": "bloqueio" if result["severity"] == "BLOQUEIO" else "alerta",
            "supervisor": supervisor_msg,
            "detector": result["detector"],
            "detail": result["detail"]
        }, ensure_ascii=False)

    # Nenhum detector disparou
    latency = (time.time() - start) * 1000
    supervisor_logger.log_supervisor_run(
        detector=None,
        severity=None,
        detail=None,
        supervisor_message=None,
        used_llm=False,
        latency_ms=latency,
        session_id=session_id,
        checkpoint_id=checkpoint_id,
    )

    return json.dumps({
        "status": "ok",
        "message": "Nenhum padrão de deriva detectado."
    }, ensure_ascii=False)
