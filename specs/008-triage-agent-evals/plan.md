# Implementation Plan: Suite de evaluación del agente de triaje

**Branch**: `008-triage-agent-evals` | **Date**: 2026-12-10 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/008-triage-agent-evals/spec.md`

## Summary

Construir la suite de evaluación de triaje del H008: un golden dataset de 10 casos etiquetados
(`evals/datasets/triage_golden.json`), cuatro scorers (`evals/scorers/triage_scorers.py`:
tres deterministas `@scorer` y un LLM-as-a-Judge vía `make_judge`), un runner comparativo
(`evals/run_triage_eval.py`) que ejecuta `triage_rules_baseline` vs `triage_langgraph_agent` en
el experimento `incidentops-triage-evals` de MLflow 3 contra el entorno aislado `db-eval`, y
pruebas 100% offline (`tests/test_week4_triage_evals.py`). La suite replica los patrones de la
suite de duplicados de la práctica guiada y no modifica nada dentro de `src/`.

## Technical Context

**Language/Version**: Python 3.12 (runtime del proyecto, gestionado con `uv`).

**Primary Dependencies**: `mlflow>=3.14.0` (SDK `mlflow.genai`: `evaluate`, `@scorer`,
`make_judge`, `Feedback`), reutiliza `langgraph`, `langchain-google-genai`, `psycopg` y
`pgvector` a través de los adaptadores existentes de `src/adapters/outbound/` (sin importarlos
directamente en el núcleo).

**Storage**: `db-eval` (pgvector, puerto 5433, perfil `eval`) para el corpus sembrado e índice
semántico; servidor MLflow 3 (puerto 5000, volumen SQLite `mlflow_data`) para experimentos y
trazas. La base operativa `db` (:5432) no se toca.

**Testing**: `pytest` 100% offline (sin red, sin credenciales, sin Docker, sin MLflow):
dobles para el clasificador y el almacén, validación estructural del dataset, y construcción
pura del juez.

**Target Platform**: Linux local con Docker Compose (perfil `eval`) para la corrida en vivo.

**Project Type**: suite de evaluación de agentes (directorio `evals/`, no empaquetado).

**Performance Goals**: N/A (corrida comparativa de 10 casos; cuota Gemini compartida entre
agente y juez espaciada con el limitador de tasa del SDK).

**Constraints**: no modificar `src/`; `mlflow` vetado por Ruff (`TID251`) en `src/domain/`,
`src/application/` y `src/adapters/inbound/`; pruebas sin red; `EVAL_DATABASE_URL` debe apuntar a
una base terminada en `_eval` distinta de `DATABASE_URL` (guardas de `seed_corpus.py`).

**Scale/Scope**: 10 casos dorados × 2 corridas × 4 scorers; corpus sembrado de 8 incidentes
canónicos.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principio / ADR | Estado | Nota |
| :--- | :--- | :--- |
| §VI Evaluación fuera del núcleo (`evals/`, `mlflow` vetado por TID251) | ✅ Pass | Todo el código nuevo vive en `evals/` y `tests/`; Ruff por capa ya bloquea `mlflow`. |
| §II Arquitectura hexagonal (ADR-003) | ✅ Pass | Sin cambios en `src/`; `evals/` importa hacia dentro (adaptadores) como `tests/`. |
| §I Dominio determinista único | ✅ Pass | La suite solo consume `TriageClassifierPort` y vocabularios del dominio; no reimplementa reglas. |
| §V Pruebas BDD obligatorias | ✅ Pass | Escenarios del spec mapeados 1:1 a `tests/test_week4_triage_evals.py` (offline). |
| ADR-009 Plataforma de evaluación | ✅ Pass | Experimento `incidentops-triage-evals`, entorno aislado del perfil `eval`, juez parametrizado. |
| ADR-008 Agente de triaje | ✅ Pass | El agente se evalúa como caja negra vía `classify(incident_id, raw_text)`. |

Sin violaciones: no hay entradas para Complexity Tracking.

## Project Structure

### Documentation (this feature)

```text
specs/008-triage-agent-evals/
├── plan.md              # This file (/speckit.plan command output)
├── research.md          # Phase 0 output (/speckit.plan command)
├── data-model.md        # Phase 1 output (/speckit.plan command)
├── quickstart.md        # Phase 1 output (/speckit.plan command)
├── contracts/           # Phase 1 output (/speckit.plan command)
└── tasks.md             # Phase 2 output (/speckit.tasks command)
```

### Source Code (repository root)

```text
evals/
├── datasets/
│   ├── dedup_golden.json        # existente (práctica guiada)
│   └── triage_golden.json       # NUEVO: 10 casos TRIAGE-01..TRIAGE-10
├── scorers/
│   ├── dedup_scorers.py         # existente (práctica guiada)
│   └── triage_scorers.py        # NUEVO: severity/team/contract + juez
├── seed_corpus.py               # existente: prepare_eval_environment() reutilizado
├── inspect_eval.py              # existente: inspector CLI reutilizado
└── run_triage_eval.py           # NUEVO: runner comparativo (--skip-judge)

tests/
└── test_week4_triage_evals.py   # NUEVO: suite offline de la feature

EVALS_LOG.md                     # NUEVO (Reto 3): bitácora con resultados reales
```

**Structure Decision**: la suite de triaje se pliega sobre el perímetro `evals/` existente
(ADR-009), añadiendo dataset, scorers y runner en paralelo a sus homólogos de duplicados; las
pruebas offline viven en `tests/` junto a la suite heredada. No se crean paquetes nuevos fuera
de ese perímetro.

## Complexity Tracking

> **Fill ONLY if Constitution Check has violations that must be justified**

Sin violaciones que justificar.
