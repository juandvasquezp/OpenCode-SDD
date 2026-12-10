# Quickstart: suite de evaluación del agente de triaje

**Feature**: `specs/008-triage-agent-evals` | **Fecha**: 2026-12-10

Guía de validación de extremo a extremo. Detalles de esquema en
[contracts/eval-suite-contract.md](contracts/eval-suite-contract.md) y de datos en
[data-model.md](data-model.md).

## Prerrequisitos

- Perfil `eval` activo: `docker compose --profile eval up -d db-eval mlflow`
  (`db-eval` pgvector en :5433, `mlflow` en :5000).
- `.env` con `EVAL_DATABASE_URL`, `MLFLOW_TRACKING_URI`, `GEMINI_API_KEY`,
  `GEMINI_MODEL`, `GEMINI_JUDGE_MODEL` y `GEMINI_EMBEDDING_MODEL`.

## 1. Verificación offline (sin red ni contenedores)

```bash
uv run ruff check src/ evals/ tests/
uv run pytest -v
```

Esperado: *All checks passed!* y 100 % de las pruebas en `PASSED`, incluida
`tests/test_week4_triage_evals.py`.

## 2. Corrida rápida solo determinista (sin juez)

```bash
uv run --env-file .env python -m evals.run_triage_eval --skip-judge
```

Esperado: resumen comparativo con `severity_exact_match/mean`,
`team_exact_match/mean` y `domain_contract_and_strategy/mean` de ambas corridas; el baseline
puntúa `no` en la métrica de contrato (estrategia `heuristic` ≠ `langgraph_agent`).

## 3. Corrida completa con juez LLM

```bash
uv run --env-file .env python -m evals.run_triage_eval
```

Esperado: las dos corridas nombradas en el experimento `incidentops-triage-evals` con las
cuatro métricas agregadas, incluida `triage_rationale_quality/mean`.

## 4. Comparación en MLflow UI

Abrir `http://localhost:5000`, experimento `incidentops-triage-evals`, comparar
`triage_rules_baseline` vs `triage_langgraph_agent` en sus 4 métricas. Alternativa remota:

```bash
uv run --env-file .env python -m evals.inspect_eval --experiment incidentops-triage-evals --output evals/triage_report.md
```

## 5. Verificación de aislamiento

- La corrida no escribe en la `db` operativa (:5432): `EVAL_DATABASE_URL` apunta a `db-eval`
  (:5433) y las guardas de `seed_corpus.py` lo validan.
- Ningún archivo de `src/` cambia: `git status` tras la corrida solo muestra artefactos de
  evaluación.
