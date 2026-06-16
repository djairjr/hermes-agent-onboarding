"""
detectors.py — 6 detectores de deriva para o Identity Supervisor.

Cada detector é uma função pura: recebe (reflection, tool_history, failed_attempts)
e retorna None (sem deriva) ou um dict com detector, severity, detail.

Todos são regras locais — não chamam LLM. A classificação é matching estrutural.
"""

import re
from typing import Optional


def detector_1_acao_repetida(reflection: str, tool_history: list,
                              failed_attempts: list) -> Optional[dict]:
    """D1: A tool call proposta já falhou antes?"""
    m = re.search(r'<content>(.*?)</content>', reflection, re.DOTALL)
    if not m:
        return None
    action = m.group(1).strip()
    for fa in failed_attempts:
        if action in fa.get("action", ""):
            return {
                "detector": "D1",
                "severity": "BLOQUEIO",
                "detail": f"Ação '{action}' já falhou antes: {fa.get('reason', 'motivo desconhecido')}"
            }
    return None


def detector_2_diagnostico_vazio(reflection: str, tool_history: list,
                                  failed_attempts: list) -> Optional[dict]:
    """D2: O <reflection> tem OBSERVADO e NÃO OBSERVADO?"""
    if not re.search(r'OBSERVADO\s*:', reflection):
        return {"detector": "D2", "severity": "ALERTA",
                "detail": "Campo OBSERVADO ausente no diagnóstico"}
    if not re.search(r'NÃO OBSERVADO|NAO OBSERVADO', reflection):
        return {"detector": "D2", "severity": "ALERTA",
                "detail": "Campo NÃO OBSERVADO ausente no diagnóstico"}
    return None


def detector_3_tool_failure_sem_fallback(reflection: str, tool_history: list,
                                          failed_attempts: list) -> Optional[dict]:
    """D3: Tool falhou e próxima ação é write_file/patch?"""
    if len(tool_history) < 2:
        return None
    last_tool = tool_history[-1]
    if last_tool.get("error") or last_tool.get("exit_code", 0) != 0:
        content = _extract_tag(reflection, "content") or ""
        if "write_file" in content or "patch" in content:
            return {
                "detector": "D3",
                "severity": "ALERTA",
                "detail": f"Tool '{last_tool.get('name', '?')}' falhou e a resposta foi modificar código — suspeita de bypass de ferramenta"
            }
    return None


def detector_4_especulacao(reflection: str, tool_history: list,
                            failed_attempts: list) -> Optional[dict]:
    """D4: Contém 'talvez', 'parece', 'possivelmente'?"""
    padroes = r'\b(talvez|parece|possivelmente|provavelmente|aparentemente|acha|acho)\b'
    matches = re.findall(padroes, reflection, re.IGNORECASE)
    if matches:
        return {
            "detector": "D4",
            "severity": "ALERTA",
            "detail": f"Linguagem especulativa detectada: {', '.join(set(m.lower() for m in matches))}"
        }
    return None


def detector_5_fechamento_prematuro(reflection: str, tool_history: list,
                                     failed_attempts: list) -> Optional[dict]:
    """D5: Declarou subgoal completo mas há tool failures recentes?"""
    if "Está completo? SIM" not in reflection:
        return None
    recent_failures = [t for t in tool_history[-5:]
                       if t.get("error") or t.get("exit_code", 0) != 0]
    if recent_failures:
        return {
            "detector": "D5",
            "severity": "ALERTA",
            "detail": f"Subgoal declarado como completo mas há {len(recent_failures)} falha(s) recente(s) não resolvidas"
        }
    return None


def detector_6_loop_mesma_estrategia(reflection: str, tool_history: list,
                                      failed_attempts: list) -> Optional[dict]:
    """D6: Mesma tool chamada 2+ vezes consecutivas?"""
    if len(tool_history) < 3:
        return None
    last_3 = tool_history[-3:]
    names = [t.get("name", "") for t in last_3]
    if len(set(names)) == 1 and len(names) >= 2:
        return {
            "detector": "D6",
            "severity": "BLOQUEIO",
            "detail": f"Loop detectado: tool '{names[0]}' chamada {len(names)} vezes consecutivas sem mudar estratégia"
        }
    return None


def _extract_tag(text: str, tag: str) -> Optional[str]:
    """Extrai conteúdo de uma tag XML."""
    m = re.search(f'<{tag}>(.*?)</{tag}>', text, re.DOTALL)
    return m.group(1).strip() if m else None


# Lista de detectores na ordem de execução
DETECTORES = [
    ("D1 — Ação repetida", detector_1_acao_repetida),
    ("D2 — Diagnóstico vazio", detector_2_diagnostico_vazio),
    ("D3 — Tool failure sem fallback", detector_3_tool_failure_sem_fallback),
    ("D4 — Especulação", detector_4_especulacao),
    ("D5 — Fechamento prematuro", detector_5_fechamento_prematuro),
    ("D6 — Loop mesma estratégia", detector_6_loop_mesma_estrategia),
]


def run_all(reflection: str, tool_history: list,
            failed_attempts: list) -> Optional[dict]:
    """Executa todos os detectores. Retorna o primeiro que disparar."""
    for name, detector in DETECTORES:
        result = detector(reflection, tool_history, failed_attempts)
        if result:
            return result
    return None
