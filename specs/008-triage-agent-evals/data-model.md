# Data Model: Suite de evaluación del agente de triaje

**Feature**: `specs/008-triage-agent-evals` | **Fecha**: 2026-12-10

Entidades de datos de la suite. Todas viven en el perímetro `evals/` (ADR-009); ninguna toca
el modelo del núcleo hexagonal.

## 1. Caso dorado de triaje (`evals/datasets/triage_golden.json`)

Lista JSON de 10 objetos, uno por caso `TRIAGE-01`..`TRIAGE-10`.

| Campo | Tipo | Regla de validación |
| :--- | :--- | :--- |
| `case_id` | `str` | Literal `TRIAGE-01`..`TRIAGE-10`, únicos y consecutivos. |
| `category` | `str` | Etiqueta pedagógica del caso (p. ej. `critico_pagos`, `trampa_lexica`, `borde_plataforma`). |
| `inputs.incident_id` | `str` | Identificador del incidente, no vacío. |
| `inputs.title` | `str` | Título breve del reporte; contexto para el juez. |
| `inputs.raw_text` | `str` | Texto del reporte; entrada real del clasificador. |
| `expectations.severity` | `str` | Literal `P0`–`P3` del vocabulario del dominio. |
| `expectations.recommended_team` | `str` | Uno de los 4 equipos válidos (`VALID_TEAMS`). |
| `expectations.expected_agent_strategy` | `str` | `"langgraph_agent"` en los 10 casos. |
| `expectations.notes` | `str` | Justificación de la etiqueta (traza pedagógica). |

**Cobertura exigida** (validada por las pruebas): las 4 severidades `P0`–`P3` y los 4 equipos
válidos aparecen al menos una vez.

## 2. Salida del clasificador (`outputs` del contrato de evaluación)

Diccionario plano producido por la función de predicción a partir de `TriageResult`:

| Campo | Tipo | Origen |
| :--- | :--- | :--- |
| `severity` | `str` | `TriageResult.severity` (P0–P3). |
| `component` | `str` | `TriageResult.component`. |
| `recommended_team` | `str` | `TriageResult.recommended_team`. |
| `duplicate_group_key` | `str` | `TriageResult.duplicate_group_key`. |
| `rationale` | `str` | `TriageResult.rationale` — objeto del juez. |
| `strategy` | `str` | `heuristic` \| `langgraph_agent` \| `heuristic_fallback`. |
| `similar_incident_ids` | `list[str]` | `TriageResult.similar_incident_ids` (tupla → lista). |

## 3. Veredictos de evaluador (`Feedback` de MLflow)

| Evaluador | Nombre de métrica | Valor | Regla |
| :--- | :--- | :--- | :--- |
| `severity_exact_match` | `severity_exact_match/mean` | `yes`/`no` | `outputs["severity"] == expectations["severity"]`. |
| `team_exact_match` | `team_exact_match/mean` | `yes`/`no` | `outputs["recommended_team"] == expectations["recommended_team"]`. |
| `domain_contract_and_strategy` | `domain_contract_and_strategy/mean` | `yes`/`no` | Literales válidos de severidad y equipo **y** `strategy == expected_agent_strategy`. |
| `triage_rationale_quality` | `triage_rationale_quality/mean` | `yes`/`no` | Juez LLM: fundamentación en `inputs` y similares, sin alucinaciones, coherente con severidad y equipo. |

Cada veredicto lleva `rationale` explicando la causa (coincidencia, discrepancia, literal
inválido, baseline heurístico o degradación a `heuristic_fallback`).

## 4. Corridas nombradas (experimento `incidentops-triage-evals`)

| Corrida | Clasificador | Parámetros registrados |
| :--- | :--- | :--- |
| `triage_rules_baseline` | `RuleBasedTriageClassifier()` (estrategia `heuristic`) | `classifier`, `judge_enabled`, `dataset_size`, `dataset`. |
| `triage_langgraph_agent` | `LangGraphTriageAgent(semantic_store=...)` sobre `db-eval` | ídem. |

Ambas corridas evalúan el mismo dataset sembrado una sola vez vía
`prepare_eval_environment()` (repositorio + almacén semántico de `db-eval`).

## 5. Relaciones

- Un **caso dorado** produce un `outputs` por corrida; cada corrida aplica los 4 evaluadores
  caso por caso y agrega `/mean` por evaluador.
- El **juez** consume `inputs` (incluye `title`), `outputs` (incluye `rationale` y
  `similar_incident_ids`) y `expectations` (incluye `notes` como contexto de referencia).
- El **entorno aislado** (`EvalEnvironment` de `seed_corpus.py`) es compartido por ambas
  corridas; la base operativa queda fuera del modelo de datos de la suite.
