# Contrato: suite de evaluación de triaje

**Feature**: `specs/008-triage-agent-evals` | **Fecha**: 2026-12-10

Contratos observables que la suite expone. La suite no añade endpoints ni canales: sus
interfaces son el dataset JSON, los módulos Python importables y la CLI del runner.

## 1. Dataset dorado (`evals/datasets/triage_golden.json`)

JSON array de 10 casos. Esquema por caso:

```json
{
  "case_id": "TRIAGE-01",
  "category": "critico_pagos",
  "inputs": {
    "incident_id": "INC-1001",
    "title": "...",
    "raw_text": "..."
  },
  "expectations": {
    "severity": "P0",
    "recommended_team": "Backend-Core",
    "expected_agent_strategy": "langgraph_agent",
    "notes": "..."
  }
}
```

Invariante: `inputs` debe coincidir exactamente con la firma de la función de predicción
(`mlflow.genai.evaluate` invoca `predict_fn(**inputs)`).

## 2. Scorers (`evals/scorers/triage_scorers.py`)

| Símbolo | Firma | Contrato |
| :--- | :--- | :--- |
| `severity_exact_match` | `@scorer (outputs: dict, expectations: dict) -> Feedback` | `yes` sii `outputs["severity"] == expectations["severity"]`. |
| `team_exact_match` | `@scorer (outputs: dict, expectations: dict) -> Feedback` | `yes` sii `outputs["recommended_team"] == expectations["recommended_team"]`. |
| `domain_contract_and_strategy` | `@scorer (outputs: dict, expectations: dict) -> Feedback` | `yes` sii severidad en `P0`–`P3`, equipo en `VALID_TEAMS` y `outputs["strategy"] == expectations["expected_agent_strategy"]`. |
| `build_triage_rationale_judge` | `(judge_model: str | None = None) -> judge` | Juez `triage_rationale_quality`, modelo `gemini:/{GEMINI_JUDGE_MODEL o default}`, veredicto `yes`/`no`, `generate_rationale_first=True`, `aggregations=["mean"]`. Construcción sin red. |

Los literales válidos se importan del dominio (`SeverityLevel`, `VALID_TEAMS`): la suite no
define vocabularios propios.

## 3. Runner (`evals/run_triage_eval.py`)

```text
uv run --env-file .env python -m evals.run_triage_eval [--skip-judge]
```

- Conecta con `MLFLOW_TRACKING_URI` (default `http://localhost:5000`), experimento
  `incidentops-triage-evals`.
- Prepara el entorno aislado con `prepare_eval_environment()` (`EVAL_DATABASE_URL`, guardas de
  aislamiento incluidas); la base operativa no se consulta.
- Ejecuta las corridas nombradas `triage_rules_baseline` y `triage_langgraph_agent` con los
  mismos evaluadores; con `--skip-judge` omite al juez.
- Imprime un resumen comparativo con las métricas `*/mean` de ambas corridas; exit 0 en éxito,
  exit 1 con `error: <mensaje>` en `stderr` si falla la preparación.
- No modifica ningún archivo de `src/`.

## 4. Métricas registradas por corrida

```text
severity_exact_match/mean
team_exact_match/mean
domain_contract_and_strategy/mean
triage_rationale_quality/mean   (ausente con --skip-judge)
```

## 5. Pruebas offline (`tests/test_week4_triage_evals.py`)

Suite 100% offline: validación estructural del dataset (10 casos, cobertura P0–P3 y 4 equipos),
veredictos positivos/negativos de los tres scorers deterministas, construcción pura del juez
(modelo `gemini:/<...>`, veredicto binario, agregación `mean`) y carga del dataset como
`inputs`/`expectations`. Ninguna prueba requiere red, credenciales, Docker ni MLflow.
