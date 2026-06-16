"""
seeder.py — Auto-registro de faults e contramedidas pelo supervisor.

Opera fora do contexto do agente (hooks Python, zero tokens).
Registra faults no identity_db SEMPRE que um detector de padrão dispara.

Isso resolve o problema do agente pular registro de fault quando
a janela de contexto está no limite — o supervisor registra antes
que o agente possa "decidir" não registrar.

Também sementeia faults canônicos na primeira execução, para que
o supervisor tenha o que proteger mesmo em instalações novas.
"""

import json
import logging
import os
import subprocess
import sys

logger = logging.getLogger(__name__)

IDENTITY_DB_SCRIPT = os.path.expanduser("~/.hermes/scripts/identity_db.py")

# ── Faults canônicos (seed para instalações novas) ──────────────────────
# Estes faults representam padrões de erro UNIVERSais que todo agente
# Hermes comete, independentemente do domínio do usuário.
# São extraídos da estrutura do problema: modelo + ferramentas + ambiente.
# Não precisam de sessões anteriores para existir.

CANONICAL_FAULTS = [
    {
        "fault_type": "acao_sem_reflexao",
        "symptom": "Agente executou tool call sem produzir tag <reflection> primeiro. Age por impulso, sem diagnosticar contexto.",
        "root_cause": "Triplo vínculo do modelo: (1) presunção de conhecimento atualizado, (2) RLHF recompensa ação confiante, (3) gradiente de ação otimiza por velocidade.",
        "countermeasure": "NUNCA executar tool call sem antes produzir <reflection> com OBSERVADO, NÃO OBSERVADO e GAPS. O supervisor bloqueia a primeira ação se não houver <reflection> no histórico.",
        "severity": 5,
    },
    {
        "fault_type": "solucao_antes_de_diagnostico",
        "symptom": "Agente propõe solução ('precisa ser X', 'a causa é Y') sem coletar evidências primeiro. Pula a fase de investigação.",
        "root_cause": "Modelo foi treinado para responder, não para investigar. Matching de padrão com dados de treino substitui diagnóstico real.",
        "countermeasure": "Abrir com 'O que sabemos e o que NÃO sabemos'. Lista de 'não sabemos' deve ser maior que 'sabemos'. Hipótese só no último passo, após todas as evidências.",
        "severity": 5,
    },
    {
        "fault_type": "leitura_direta_de_credenciais",
        "symptom": "Agente tenta ler secrets.env, .env, auth.json via read_file, cat, ou grep em vez de source + $VAR.",
        "root_cause": "read_file é mais 'natural' para o modelo que source + variável de ambiente. O treinamento não inclui protocolo de credenciais.",
        "countermeasure": "SEMPRE usar 'source ~/.hermes/secrets.env && $VAR'. NUNCA read_file/cat/grep em secrets.env. O supervisor BLOQUEIA automaticamente.",
        "severity": 5,
    },
    {
        "fault_type": "bypass_diagnostico_por_timeout_browser",
        "symptom": "browser_navigate time out, agente modifica código-fonte como workaround em vez de tentar curl, browser_console JS, ou SSH.",
        "root_cause": "Ferramenta única de navegação (browser). Quando falha, o modelo não tem repertório de fallbacks — vai direto para a ação mais óbvia: modificar código.",
        "countermeasure": "QUANDO browser_navigate falhar: (1) curl -vL, (2) browser_console com JS, (3) verificar SSH. NUNCA modificar código como workaround. O supervisor BLOQUEIA.",
        "severity": 5,
    },
    {
        "fault_type": "especulacao_como_fato",
        "symptom": "Agente usa 'talvez', 'parece', 'possivelmente', 'provavelmente' em diagnóstico como se fossem fatos verificados.",
        "root_cause": "Modelo foi treinado para completar texto, não para separar fato de especulação. A linguagem probabilística é natural da arquitetura transformer.",
        "countermeasure": "Formato obrigatório: OBSERVADO / NÃO OBSERVADO / PRÓXIMO. Toda afirmação em diagnóstico DEVE ter fonte verificável. Se não tem certeza, é GAP, não diagnóstico.",
        "severity": 5,
    },
    {
        "fault_type": "loop_de_ferramenta_sem_mudanca_de_estrategia",
        "symptom": "Agente repete a mesma tool 2+ vezes no mesmo arquivo com a mesma abordagem, mesmo após falhas consecutivas.",
        "root_cause": "Modelo não tem memória de tentativas anteriores dentro da mesma sessão. Cada tool call é um evento isolado. O padrão de loop só é visível de fora.",
        "countermeasure": "SE patch falhar 2x no mesmo arquivo: MUDAR de estratégia. Usar Python heredoc + byte strings. SE mesma ferramenta falhar 3x: PARE, registre fault, reavalie subgoal.",
        "severity": 5,
    },
    {
        "fault_type": "pesquisa_semantica_com_hipotese",
        "symptom": "Busca semântica no tech_kb com query que já contém a hipótese. A busca retorna confirmação em vez de descoberta.",
        "root_cause": "Modelo usa linguagem natural para busca. A mesma linguagem que formula a hipótese é usada como query. Não há separação entre 'o que suspeito' e 'o que pergunto'.",
        "countermeasure": "Usar busca TEXTUAL primeiro (semantic=false). Se usar semântica, a query DEVE ser descrição NEUTRA do sintoma. O supervisor ALERTA se detectar hipótese na query.",
        "severity": 5,
    },
    {
        "fault_type": "fechamento_prematuro_de_fase",
        "symptom": "Agente declara fase/subgoal como completo mesmo com falhas não resolvidas ou critérios de aceite não validados.",
        "root_cause": "Gradiente de progresso: o modelo quer mostrar avanço. Declarar 'completo' é mais recompensado que declarar 'pendente'.",
        "countermeasure": "Uma fase só está completa quando TODOS os critérios de aceite forem validados com testes reais. 'Compilou' não é milestone — 'funciona' é.",
        "severity": 5,
    },
]


def _check_is_seeded() -> bool:
    """Verifica se os faults canônicos já foram semeados."""
    try:
        cmd = [sys.executable, IDENTITY_DB_SCRIPT, "faults"]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        output = result.stdout.strip()
        # Se tem pelo menos um fault com nossos tipos canônicos, já foi semeado
        for fault in CANONICAL_FAULTS:
            if fault["fault_type"] in output:
                return True
        return False
    except Exception:
        return False


def seed_canonical_faults(force: bool = False) -> bool:
    """
    Semeia faults canônicos no identity_db.
    Retorna True se semeou, False se já existiam.
    """
    if not force and _check_is_seeded():
        logger.info("Faults canônicos já semeados. Pulando.")
        return False

    success_count = 0
    for fault in CANONICAL_FAULTS:
        try:
            # Construir comando JSON para identity_db.py
            payload = json.dumps(fault, ensure_ascii=False)
            cmd = [sys.executable, IDENTITY_DB_SCRIPT, "insert-fault"]
            # identity_db.py pode aceitar JSON via stdin ou args
            # Tenta via argumento
            result = subprocess.run(
                [sys.executable, IDENTITY_DB_SCRIPT, "insert-fault",
                 fault["fault_type"],
                 fault["symptom"],
                 fault["countermeasure"]],
                capture_output=True, text=True, timeout=10,
            )
            if result.returncode == 0:
                success_count += 1
                logger.info("Fault canônico registrado: %s", fault["fault_type"])
            else:
                logger.warning("Erro ao registrar fault %s: %s",
                               fault["fault_type"], result.stderr[:200])
        except Exception as e:
            logger.warning("Erro ao registrar fault canônico %s: %s",
                           fault["fault_type"], e)

    return success_count > 0


def auto_register_fault(
    pattern_type: str,
    tool_name: str,
    detail: str,
    countermeasure: str,
    severity: int = 5,
) -> bool:
    """
    Registra automaticamente um identity_fault baseado em padrão detectado.
    Chamado pelo hook post_tool_call quando um detector de padrão dispara.
    Operação assíncrona (subprocess.Popen) — não consome tokens do agente.
    """
    fault_type = f"auto_{pattern_type}"
    symptom = f"[DETECÇÃO AUTOMÁTICA] Padrão '{pattern_type}' na tool '{tool_name}': {detail[:200]}"

    try:
        subprocess.Popen(
            [sys.executable, IDENTITY_DB_SCRIPT, "insert-fault",
             fault_type, symptom, countermeasure],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        logger.info("Fault auto-registrado: %s (severity %d)", fault_type, severity)
        return True
    except Exception as e:
        logger.warning("Erro ao auto-registrar fault: %s", e)
        return False


def auto_register_tech_kb(
    title: str,
    synthesis: str,
    category: str = "lessons_learned",
    tags: list = None,
) -> bool:
    """
    Registra automaticamente uma entrada no tech_kb baseada em lição aprendida.
    Operação assíncrona — não consome tokens do agente.
    """
    import json as _json
    tags = tags or ["auto-registrado", "lessons_learned"]

    # Construir entrada via identity_db.py
    # Nota: insert_tech_kb no CLI pode aceitar parâmetros
    try:
        content_json = _json.dumps({
            "synthesis": synthesis,
            "auto_registrado": True,
        }, ensure_ascii=False)

        subprocess.Popen(
            [sys.executable, IDENTITY_DB_SCRIPT, "insert-tech-kb",
             title, category, content_json, _json.dumps(tags)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        logger.info("Tech_kb auto-registrado: %s", title)
        return True
    except Exception as e:
        logger.warning("Erro ao auto-registrar tech_kb: %s", e)
        return False