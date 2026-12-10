# -*- coding: utf-8 -*-
"""Scorers de la evaluación de `LangGraphDuplicateDetector` (Semana 4).

Dos graders deterministas (`@scorer`) que verifican la decisión exacta
(`is_duplicate` + `duplicate_of`) y la estrategia operativa (`strategy`,
incluido el cortocircuito sin LLM), y un LLM-as-a-Judge
(`build_dedup_rationale_judge`) que evalúa la calidad abierta del campo
`rationale` con una rúbrica explícita.

El juez usa `generate_rationale_first=True` para obligarlo a razonar
antes de emitir el veredicto, y se configura con `GEMINI_JUDGE_MODEL`
(distinto de `GEMINI_MODEL`) para mitigar el sesgo de auto-preferencia.
"""

import os
from typing import Literal, Optional

from mlflow.entities import Feedback
from mlflow.genai import scorer
from mlflow.genai.judges import make_judge

#: Estrategias del detector que el scorer de operación reconoce (ADR-007).
STRATEGY_SHORT_CIRCUIT = "semantic_short_circuit"
STRATEGY_LLM_VERIFICATION = "semantic_llm_verification"
STRATEGY_FALLBACK = "heuristic_fallback"

DEFAULT_JUDGE_MODEL = "gemini-2.5-flash"


def _with_mean_aggregation(judge):
    """Fija la agregación `mean` del juez para que MLflow registre su métrica.

    `make_judge` construye jueces con `aggregations=[]` (lista vacía, no
    `None`), por lo que `mlflow.genai.evaluate` no calcula ninguna métrica
    agregada para ellos: los veredictos quedan en las trazas pero
    `dedup_rationale_groundedness/mean` nunca aparece en la corrida. Fijar
    `["mean"]` explícitamente restaura la paridad con los scorers `@scorer`.
    """
    judge.aggregations = ["mean"]
    return judge


@scorer
def duplicate_decision_exact(outputs: dict, expectations: dict) -> Feedback:
    """Scorer determinista: la decisión de duplicado debe ser exacta.

    Devuelve `"yes"` solo si `is_duplicate` coincide en valor booleano Y
    el conjunto de `duplicate_of` es idéntico al esperado.
    """
    actual_duplicate = bool(outputs.get("is_duplicate"))
    expected_duplicate = bool(expectations.get("is_duplicate"))
    actual_of = {str(item) for item in (outputs.get("duplicate_of") or [])}
    expected_of = {str(item) for item in (expectations.get("duplicate_of") or [])}

    decision_match = actual_duplicate == expected_duplicate
    ids_match = actual_of == expected_of
    value = "yes" if (decision_match and ids_match) else "no"

    if decision_match and ids_match:
        rationale = (
            f"Coincide la decisión ({actual_duplicate}) y el conjunto de "
            f"duplicados {sorted(actual_of)}."
        )
    else:
        rationale = (
            f"Discrepancia: is_duplicate esperado {expected_duplicate} vs real "
            f"{actual_duplicate}; duplicate_of esperado {sorted(expected_of)} "
            f"vs real {sorted(actual_of)}."
        )
    return Feedback(name="duplicate_decision_exact", value=value, rationale=rationale)


@scorer
def short_circuit_strategy(outputs: dict, expectations: dict) -> Feedback:
    """Scorer determinista: la estrategia operativa debe ser la esperada.

    Reglas:
    1. `heuristic_fallback` siempre es `"no"`: revela una degradación
       silenciosa del agente (almacén o modelo caídos) que la exactitud
       final por sí sola ocultaría.
    2. Si la expectativa es `semantic_short_circuit` (incidente único sin
       candidatos), se exige exactamente esa estrategia: valida que el
       agente no gastó llamadas al LLM cuando no hacían falta.
    3. En cualquier otro caso se exige `semantic_llm_verification`.
    """
    strategy = str(outputs.get("strategy", ""))
    expected_strategy = str(expectations.get("expected_agent_strategy", ""))

    if strategy == STRATEGY_FALLBACK:
        return Feedback(
            name="short_circuit_strategy",
            value="no",
            rationale=(
                "El detector cayó en heuristic_fallback: degradación silenciosa "
                "del agente ante un fallo del almacén o del modelo."
            ),
        )

    if expected_strategy == STRATEGY_SHORT_CIRCUIT:
        required = STRATEGY_SHORT_CIRCUIT
    else:
        required = STRATEGY_LLM_VERIFICATION

    value = "yes" if strategy == required else "no"
    if value == "yes":
        rationale = f"Estrategia operativa correcta: {strategy}."
    else:
        rationale = f"Estrategia esperada {required} vs real {strategy}."
    return Feedback(name="short_circuit_strategy", value=value, rationale=rationale)


def build_dedup_rationale_judge(judge_model: Optional[str] = None):
    """Construye el LLM-as-a-Judge de la calidad del `rationale`.

    El juez evalúa que la justificación del detector sea coherente con la
    decisión, cite síntomas reales del reporte sin alucinar causas y
    distinga falsos positivos de duplicados reales. Usa el modelo
    configurado en `GEMINI_JUDGE_MODEL` (por defecto `gemini-2.5-flash`)
    con el formato `gemini:/<modelo>` nativo de MLflow 3 y
    `generate_rationale_first=True` para mitigar el sesgo de verbosidad.

    La construcción es pura: no realiza llamadas de red.
    """
    model_name = judge_model or os.environ.get("GEMINI_JUDGE_MODEL") or DEFAULT_JUDGE_MODEL
    instructions = (
        "Eres un ingeniero de guardia senior que audita la justificación "
        "(campo rationale) escrita por un detector automático de incidentes "
        "duplicados.\n\n"
        "Recibirás el incidente entrante en {{ inputs }}, la decisión del "
        "detector en {{ outputs }} y la expectativa de referencia en "
        "{{ expectations }}.\n\n"
        "Evalúa ÚNICAMENTE la calidad del campo outputs['rationale'] con esta "
        "rúbrica:\n"
        "1. COHERENCIA: la justificación debe ser consistente con la decisión "
        "final (is_duplicate y duplicate_of). Una justificación que concluye "
        "'es duplicado' cuando la decisión dice lo contrario (o viceversa) es "
        "inválida.\n"
        "2. AUSENCIA DE ALUCINACIONES: la justificación debe citar síntomas, "
        "componentes o causas raíz que aparezcan realmente en el incidente "
        "entrante o en los candidatos mencionados. Inventar síntomas o causas "
        "que no están en los textos es inválido.\n"
        "3. DISCRIMINACIÓN: en los falsos positivos esperados (expectations "
        "indica is_duplicate=false), la justificación debe explicar la causa "
        "raíz que distingue al incidente entrante de los candidatos; en los "
        "duplicados reales, debe identificar la falla compartida.\n\n"
        "Responde 'yes' solo si la justificación cumple las tres reglas; "
        "responde 'no' si es vaga, incoherente, alucinada o no distingue la "
        "causa raíz."
    )
    judge = make_judge(
        name="dedup_rationale_groundedness",
        instructions=instructions,
        model=f"gemini:/{model_name}",
        feedback_value_type=Literal["yes", "no"],
        generate_rationale_first=True,
    )
    return _with_mean_aggregation(judge)
