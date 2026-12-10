# -*- coding: utf-8 -*-
"""Scorers de la evaluación de `LangGraphTriageAgent` (Semana 4, H008).

Tres graders deterministas (`@scorer`) que verifican la exactitud de la
severidad, la exactitud del equipo recomendado y el cumplimiento del
contrato de dominio con la estrategia agéntica (detectando tanto la
ejecución del baseline heurístico como degradaciones silenciosas a
`heuristic_fallback`), y un LLM-as-a-Judge
(`build_triage_rationale_judge`) que evalúa la calidad abierta del campo
`rationale` con una rúbrica explícita.

El juez usa `generate_rationale_first=True` para obligarlo a razonar
antes de emitir el veredicto, y se configura con `GEMINI_JUDGE_MODEL`
(distinto de `GEMINI_MODEL`) para mitigar el sesgo de auto-preferencia.
"""

import os
from typing import Literal, Optional, get_args

from mlflow.entities import Feedback
from mlflow.genai import scorer
from mlflow.genai.judges import make_judge

from src.domain.models import VALID_TEAMS, SeverityLevel

#: Estrategia agéntica que el contrato de la corrida del agente exige (ADR-008).
STRATEGY_AGENT = "langgraph_agent"
#: Estrategia del baseline determinista: puntúa `no` en el contrato del agente.
STRATEGY_HEURISTIC = "heuristic"
#: Degradación silenciosa del agente: siempre puntúa `no` en el contrato.
STRATEGY_FALLBACK = "heuristic_fallback"

#: Vocabulario cerrado de severidades: única fuente es el tipo del dominio.
VALID_SEVERITIES = frozenset(get_args(SeverityLevel))

DEFAULT_JUDGE_MODEL = "gemini-2.5-flash"


def _with_mean_aggregation(judge):
    """Fija la agregación `mean` del juez para que MLflow registre su métrica.

    `make_judge` construye jueces con `aggregations=[]` (lista vacía, no
    `None`), por lo que `mlflow.genai.evaluate` no calcula ninguna métrica
    agregada para ellos: los veredictos quedan en las trazas pero
    `triage_rationale_quality/mean` nunca aparece en la corrida. Fijar
    `["mean"]` explícitamente restaura la paridad con los scorers `@scorer`.
    """
    judge.aggregations = ["mean"]
    return judge


@scorer
def severity_exact_match(outputs: dict, expectations: dict) -> Feedback:
    """Scorer determinista: la severidad obtenida debe ser exacta.

    Devuelve `"yes"` solo si `outputs["severity"]` coincide literalmente con
    `expectations["severity"]`.
    """
    actual = str(outputs.get("severity", ""))
    expected = str(expectations.get("severity", ""))

    value = "yes" if actual == expected else "no"
    if value == "yes":
        rationale = f"Severidad exacta: {actual}."
    else:
        rationale = f"Severidad esperada {expected} vs obtenida {actual}."
    return Feedback(name="severity_exact_match", value=value, rationale=rationale)


@scorer
def team_exact_match(outputs: dict, expectations: dict) -> Feedback:
    """Scorer determinista: el equipo recomendado debe ser exacto.

    Devuelve `"yes"` solo si `outputs["recommended_team"]` coincide
    literalmente con `expectations["recommended_team"]`.
    """
    actual = str(outputs.get("recommended_team", ""))
    expected = str(expectations.get("recommended_team", ""))

    value = "yes" if actual == expected else "no"
    if value == "yes":
        rationale = f"Equipo recomendado exacto: {actual}."
    else:
        rationale = f"Equipo esperado {expected} vs obtenido {actual}."
    return Feedback(name="team_exact_match", value=value, rationale=rationale)


@scorer
def domain_contract_and_strategy(outputs: dict, expectations: dict) -> Feedback:
    """Scorer determinista: contrato de dominio y estrategia agéntica.

    Reglas:
    1. La severidad debe pertenecer a los literales permitidos del dominio
       (`P0`–`P3`) y el equipo recomendado a los cuatro equipos válidos:
       una salida fuera del vocabulario cerrado es un contrato roto.
    2. La estrategia debe ser la esperada para la corrida del agente
       (`langgraph_agent`): el baseline heurístico (`heuristic`) y la
       degradación silenciosa (`heuristic_fallback`) puntúan `no`, cada una
       con su causa distinta en el rationale del veredicto.
    """
    severity = str(outputs.get("severity", ""))
    team = str(outputs.get("recommended_team", ""))
    strategy = str(outputs.get("strategy", ""))
    expected_strategy = str(expectations.get("expected_agent_strategy", ""))

    if severity not in VALID_SEVERITIES:
        return Feedback(
            name="domain_contract_and_strategy",
            value="no",
            rationale=f"Severidad fuera del vocabulario cerrado del dominio: {severity!r}.",
        )
    if team not in VALID_TEAMS:
        return Feedback(
            name="domain_contract_and_strategy",
            value="no",
            rationale=f"Equipo recomendado fuera del vocabulario cerrado del dominio: {team!r}.",
        )
    if strategy == STRATEGY_FALLBACK:
        return Feedback(
            name="domain_contract_and_strategy",
            value="no",
            rationale=(
                "El agente cayó en heuristic_fallback: degradación silenciosa "
                "ante un fallo del modelo o una salida fuera de vocabulario."
            ),
        )
    if strategy != expected_strategy:
        return Feedback(
            name="domain_contract_and_strategy",
            value="no",
            rationale=(
                f"Estrategia esperada {expected_strategy} vs obtenida {strategy}: "
                "la corrida del agente exige clasificación agéntica, no baseline heurístico."
            ),
        )
    return Feedback(
        name="domain_contract_and_strategy",
        value="yes",
        rationale=(
            f"Contrato pleno: severidad {severity} y equipo {team} dentro del "
            f"vocabulario, estrategia {strategy}."
        ),
    )


def build_triage_rationale_judge(judge_model: Optional[str] = None):
    """Construye el LLM-as-a-Judge de la calidad del `rationale` de triaje.

    El juez evalúa que la justificación del clasificador esté fundamentada
    exclusivamente en el reporte y en los incidentes similares recuperados,
    sin alucinaciones, y que justifique coherentemente la severidad y el
    equipo elegidos. Usa el modelo configurado en `GEMINI_JUDGE_MODEL` (por
    defecto `gemini-2.5-flash`) con el formato `gemini:/<modelo>` nativo de
    MLflow 3 y `generate_rationale_first=True` para mitigar el sesgo de
    verbosidad.

    La construcción es pura: no realiza llamadas de red.
    """
    model_name = judge_model or os.environ.get("GEMINI_JUDGE_MODEL") or DEFAULT_JUDGE_MODEL
    instructions = (
        "Eres un ingeniero de guardia senior que audita la justificación "
        "(campo rationale) escrita por un clasificador automático de "
        "incidentes.\n\n"
        "Recibirás el incidente entrante en {{ inputs }}, la clasificación "
        "del clasificador en {{ outputs }} y la expectativa de referencia en "
        "{{ expectations }}.\n\n"
        "Evalúa ÚNICAMENTE la calidad del campo outputs['rationale'] con esta "
        "rúbrica:\n"
        "1. FUNDAMENTACIÓN: la justificación debe basarse exclusivamente en "
        "el reporte entrante (inputs['raw_text']) y, si se citan, en los "
        "incidentes similares recuperados (outputs['similar_incident_ids'] "
        "como referencia de contexto). Inventar síntomas, causas o "
        "antecedentes que no están en esos textos es inválido.\n"
        "2. AUSENCIA DE ALUCINACIONES: la justificación no debe afirmar "
        "hechos que contradigan el reporte ni atribuir al incidente "
        "condiciones inexistentes.\n"
        "3. COHERENCIA: la justificación debe justificar coherentemente la "
        "severidad (outputs['severity']) y el equipo recomendado "
        "(outputs['recommended_team']) elegidos: la gravedad declarada debe "
        "corresponder al impacto descrito y el equipo debe ser el "
        "competente para esa causa raíz.\n\n"
        "Responde 'yes' solo si la justificación cumple las tres reglas; "
        "responde 'no' si es vaga, incoherente, alucinada o no justifica la "
        "severidad y el equipo elegidos."
    )
    judge = make_judge(
        name="triage_rationale_quality",
        instructions=instructions,
        model=f"gemini:/{model_name}",
        feedback_value_type=Literal["yes", "no"],
        generate_rationale_first=True,
    )
    return _with_mean_aggregation(judge)
