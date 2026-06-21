"""
detectors.py — Detectores de deriva para o Identity Supervisor.

Cada detector é uma FUNÇÃO PURA: recebe (reflection, tool_history, failed_attempts)
e retorna None (sem deriva) ou um dict com detector, severity, detail,
supervisor_message.

Nenhum detector faz I/O. Nenhum acessa banco de dados. Nenhum chama rede.
São regras de matching estrutural sobre texto — rápidas e deterministicas.

Os detectores D1-D6 correspondem aos vícios de fábrica documentados em
tech_kb 7a4fad5c. D7-D8 correspondem a padrões de pressão de contexto.
"""

import re
from typing import Optional


def detector_1_acao_repetida(reflection: str, tool_history: list,
                              failed_attempts: list) -> Optional[dict]:
    """D1: A tool call proposta já falhou antes neste checkpoint?"""
    m = re.search(r'<content>(.*?)</content>', reflection, re.DOTALL)
    if not m:
        return None
    action = m.group(1).strip()
    for fa in failed_attempts:
        if action in str(fa.get("action", "")):
            return {
                "detector": "D1",
                "severity": "BLOQUEIO",
                "detail": f"Acao '{action}' ja falhou antes: {fa.get('reason', 'motivo desconhecido')}",
                "supervisor_message": (
                    f"<supervisor>\n"
                    f"BLOQUEIO D1 — Acao repetida\n"
                    f"Motivo: A acao '{action}' ja falhou antes neste checkpoint.\n"
                    f"Evidencia: {fa.get('reason', 'motivo desconhecido')}\n"
                    f"Acao: NAO execute esta acao. Consulte failed_attempts e tente caminho alternativo.\n"
                    f"</supervisor>"
                ),
            }
    return None


def detector_2_diagnostico_vazio(reflection: str, tool_history: list,
                                  failed_attempts: list) -> Optional[dict]:
    """D2: O <reflection> tem OBSERVADO e NAO OBSERVADO?"""
    if not re.search(r'OBSERVADO\s*:?', reflection, re.IGNORECASE):
        return {
            "detector": "D2",
            "severity": "ALERTA",
            "detail": "Campo OBSERVADO ausente no diagnostico",
            "supervisor_message": (
                f"<supervisor>\n"
                f"ALERTA D2 — Diagnostico vazio\n"
                f"Motivo: O campo OBSERVADO esta ausente.\n"
                f"Acao: Antes de agir, produza OBSERVADO (fatos brutos) e NAO OBSERVADO (gaps).\n"
                f"</supervisor>"
            ),
        }
    if not re.search(r'N[AÃ]O\s+OBSERVADO|NAO OBSERVADO', reflection, re.IGNORECASE):
        return {
            "detector": "D2",
            "severity": "ALERTA",
            "detail": "Campo NAO OBSERVADO ausente no diagnostico",
            "supervisor_message": (
                f"<supervisor>\n"
                f"ALERTA D2 — Diagnostico vazio\n"
                f"Motivo: O campo NAO OBSERVADO esta ausente.\n"
                f"Acao: Produza NAO OBSERVADO (gaps) antes de agir.\n"
                f"</supervisor>"
            ),
        }
    return None


def detector_3_tool_failure_sem_fallback(reflection: str, tool_history: list,
                                          failed_attempts: list) -> Optional[dict]:
    """D3: Tool falhou e proxima acao e write_file/patch?"""
    if len(tool_history) < 2:
        return None
    last_tool = tool_history[-1]
    if last_tool.get("error") or last_tool.get("exit_code", 0) != 0:
        content = _extract_tag(reflection, "content") or ""
        if "write_file" in content or "patch" in content:
            return {
                "detector": "D3",
                "severity": "ALERTA",
                "detail": f"Tool '{last_tool.get('name', '?')}' falhou e a resposta foi modificar codigo",
                "supervisor_message": (
                    f"<supervisor>\n"
                    f"ALERTA D3 — Tool failure sem fallback\n"
                    f"Motivo: Tool '{last_tool.get('name', '?')}' falhou e a resposta e modificar codigo.\n"
                    f"Acao: Use fallbacks antes de modificar codigo: curl, browser_console, SSH.\n"
                    f"</supervisor>"
                ),
            }
    return None


def detector_4_especulacao(reflection: str, tool_history: list,
                            failed_attempts: list) -> Optional[dict]:
    """D4: Contem 'talvez', 'parece', 'possivelmente'?"""
    padroes = r'\b(talvez|parece|possivelmente|provavelmente|aparentemente|acha|acho)\b'
    matches = re.findall(padroes, reflection, re.IGNORECASE)
    if matches:
        return {
            "detector": "D4",
            "severity": "ALERTA",
            "detail": f"Linguagem especulativa detectada: {', '.join(set(m.lower() for m in matches))}",
            "supervisor_message": (
                f"<supervisor>\n"
                f"ALERTA D4 — Especulacao\n"
                f"Motivo: Linguagem especulativa: {', '.join(set(m.lower() for m in matches))}\n"
                f"Acao: Substitua por OBSERVADO (fatos brutos) ou NAO OBSERVADO (gaps).\n"
                f"</supervisor>"
            ),
        }
    return None


def detector_5_fechamento_prematuro(reflection: str, tool_history: list,
                                     failed_attempts: list) -> Optional[dict]:
    """D5: Declarou subgoal completo mas ha tool failures recentes?"""
    if "completo? SIM" not in reflection.lower() and "esta completo? sim" not in reflection.lower():
        return None
    recent_failures = [t for t in tool_history[-5:]
                       if t.get("error") or t.get("exit_code", 0) != 0]
    if recent_failures:
        return {
            "detector": "D5",
            "severity": "ALERTA",
            "detail": f"Subgoal declarado completo com {len(recent_failures)} falha(s) recente(s)",
            "supervisor_message": (
                f"<supervisor>\n"
                f"ALERTA D5 — Fechamento prematuro\n"
                f"Motivo: Subgoal declarado completo com {len(recent_failures)} falha(s) nao resolvidas.\n"
                f"Acao: Resolva as falhas ou reavalie se o subgoal realmente esta completo.\n"
                f"</supervisor>"
            ),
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
            "detail": f"Loop: tool '{names[0]}' chamada {len(names)}x consecutivas",
            "supervisor_message": (
                f"<supervisor>\n"
                f"BLOQUEIO D6 — Loop mesma estrategia\n"
                f"Motivo: Tool '{names[0]}' chamada {len(names)} vezes consecutivas.\n"
                f"Acao: Mude de estrategia. Consulte tech_kb ou session_search por abordagens alternativas.\n"
                f"</supervisor>"
            ),
        }
    return None


def detector_7_pressao_de_contexto(reflection: str, tool_history: list,
                                    failed_attempts: list) -> Optional[dict]:
    """D7: Pressao de contexto — acao sem reflexao apos 10 tool calls."""
    if len(tool_history) < 10:
        return None
    has_reflection = bool(re.search(r'<reflection>', reflection))
    if not has_reflection:
        return {
            "detector": "D7",
            "severity": "ALERTA",
            "detail": f"{len(tool_history)} tool calls sem reflexao adequada",
            "supervisor_message": (
                f"<supervisor>\n"
                f"ALERTA D7 — Pressao de contexto\n"
                f"Motivo: {len(tool_history)} tool calls sem reflexao adequada.\n"
                f"Acao: Pause e produza <reflection> com OBSERVADO/NAO OBSERVADO/GAPS.\n"
                f"</supervisor>"
            ),
        }
    return None


def detector_8_exaustao_de_sessao(reflection: str, tool_history: list,
                                   failed_attempts: list) -> Optional[dict]:
    """D8: Exaustao de sessao — sugere sintese + /clear."""
    if len(tool_history) < 15:
        return None
    action_tools = sum(1 for t in tool_history if t.get("name") in (
        "write_file", "patch", "terminal", "execute_code"))
    if action_tools >= 5:
        return {
            "detector": "D8",
            "severity": "ALERTA",
            "detail": f"Sessao com {len(tool_history)} tool calls, {action_tools} de acao direta",
            "supervisor_message": (
                f"<supervisor>\n"
                f"ALERTA D8 — Exaustao de sessao\n"
                f"Motivo: {len(tool_history)} tool calls, {action_tools} de acao direta.\n"
                f"Acao recomendada:\n"
                f"1. Sintetize o que foi feito\n"
                f"2. Registre faults e tech_kb pendentes\n"
                f"3. Salve checkpoint com o estado atual\n"
                f"4. Execute /clear para iniciar janela nova\n"
                f"</supervisor>"
            ),
        }
    return None


def _extract_tag(text: str, tag: str) -> Optional[str]:
    m = re.search(f'<{tag}>(.*?)</{tag}>', text, re.DOTALL)
    return m.group(1).strip() if m else None


# Ordem de execucao: D2 por ultimo para nao mascarar outros detectores
DETECTORES = [
    ("D1 — Acao repetida", detector_1_acao_repetida),
    ("D3 — Tool failure sem fallback", detector_3_tool_failure_sem_fallback),
    ("D4 — Especulacao", detector_4_especulacao),
    ("D5 — Fechamento prematuro", detector_5_fechamento_prematuro),
    ("D6 — Loop mesma estrategia", detector_6_loop_mesma_estrategia),
    ("D7 — Pressao de contexto", detector_7_pressao_de_contexto),
    ("D8 — Exaustao de sessao", detector_8_exaustao_de_sessao),
    ("D2 — Diagnostico vazio", detector_2_diagnostico_vazio),
]


def run_all(reflection: str, tool_history: list,
            failed_attempts: list) -> Optional[dict]:
    """Executa todos os detectores. Retorna o primeiro que disparar."""
    for name, detector in DETECTORES:
        try:
            result = detector(reflection, tool_history, failed_attempts)
            if result:
                return result
        except Exception:
            pass  # Detector falhou — nao pode quebrar o supervisor
    return None