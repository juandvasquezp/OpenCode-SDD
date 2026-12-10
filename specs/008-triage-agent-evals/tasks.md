# Tasks: Suite de evaluación del agente de triaje

**Input**: Design documents from `/specs/008-triage-agent-evals/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/eval-suite-contract.md,
quickstart.md

**Tests**: Incluidos — el spec los exige (FR-009, RNF: suite 100 % offline en
`tests/test_week4_triage_evals.py`).

**Organization**: Tareas agrupadas por historia de usuario para implementación y prueba
independientes.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Ejecutable en paralelo (archivos distintos, sin dependencias pendientes)
- **[Story]**: Historia de usuario (US1..US5)
- Rutas exactas en cada descripción

## Path Conventions

Proyecto único: `evals/` y `tests/` en la raíz del repositorio (perímetro de evaluación, ADR-009).

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Verificación de prerrequisitos antes de tocar la suite

- [x] T001 Verificar prerrequisitos del perfil `eval`: `docker compose --profile eval config -q`
  en verde, contenedores `db-eval` (:5433) y `mlflow` (:5000) operables, y `.env` con
  `EVAL_DATABASE_URL`, `MLFLOW_TRACKING_URI`, `GEMINI_API_KEY`, `GEMINI_MODEL`,
  `GEMINI_JUDGE_MODEL` y `GEMINI_EMBEDDING_MODEL` (nada se ejecuta en vivo en esta fase)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Sin tareas fundamentales nuevas: `evals/seed_corpus.py` (corpus canónico +
`prepare_eval_environment()` con guardas de aislamiento), `evals/inspect_eval.py` y la
infraestructura del perfil `eval` ya existen de la práctica guiada y se reutilizan tal cual.

**Checkpoint**: La suite puede comenzar directamente con las historias de usuario.

---

## Phase 3: User Story 1 - Corpus dorado representativo (Priority: P1) 🎯 MVP

**Goal**: Diez casos etiquetados `TRIAGE-01..TRIAGE-10` que fijan el contrato de medición.

**Independent Test**: `uv run pytest tests/test_week4_triage_evals.py -k golden` en verde:
estructura, unicidad y cobertura de severidades (P0–P3) y equipos.

### Implementation for User Story 1

- [x] T002 [US1] Crear `evals/datasets/triage_golden.json` con los 10 casos de
  `data-model.md` §1 (`Caso dorado`): `case_id` (`TRIAGE-01`..`TRIAGE-10`), `category`,
  `inputs.incident_id`, `inputs.title`, `inputs.raw_text`, `expectations.severity`,
  `expectations.recommended_team`, `expectations.expected_agent_strategy` (`"langgraph_agent"`
  en los 10) y `expectations.notes`; etiquetas exactas de `research.md` §6 (TRIAGE-01..09
  heredados de semanas 1–3; TRIAGE-10 nuevo de borde: Ingress de Kubernetes → P1,
  `Platform-SRE`)
- [x] T003 [P] [US1] Escribir las pruebas de validación estructural del dataset en
  `tests/test_week4_triage_evals.py`: 10 casos únicos y consecutivos, llaves exactas de
  `inputs`/`expectations` (`data-model.md` §1), severidades dentro de `P0`–`P3` y equipos dentro
  de `VALID_TEAMS`, cobertura completa de las 4 severidades y los 4 equipos, y carga como lista
  `{"inputs": ..., "expectations": ...}` lista para `mlflow.genai.evaluate`

**Checkpoint**: El contrato de medición existe y valida offline.

---

## Phase 4: User Story 2 - Exactitud de severidad y equipo (Priority: P1)

**Goal**: Los scorers deterministas de exactitud caso por caso.

**Independent Test**: `uv run pytest tests/test_week4_triage_evals.py -k exact_match` en verde
con casos positivos y negativos.

### Implementation for User Story 2

- [x] T004 [US2] Implementar `severity_exact_match` y `team_exact_match` (`@scorer`,
  `Feedback` `yes`/`no` con `rationale`) en `evals/scorers/triage_scorers.py` según
  `contracts/eval-suite-contract.md` §2
- [x] T005 [P] [US2] Escribir en `tests/test_week4_triage_evals.py` las pruebas positivas y
  negativas de ambos scorers (coincidencia → `yes`; divergencia → `no`), invocándolos como
  funciones puras con salidas sintéticas, sin red

**Checkpoint**: La exactitud dura de severidad y equipo se mide y se prueba.

---

## Phase 5: User Story 3 - Contrato de dominio y estrategia (Priority: P1)

**Goal**: El scorer que detecta literales inválidos y degradaciones silenciosas.

**Independent Test**: `uv run pytest tests/test_week4_triage_evals.py -k contract` en verde:
literal fuera de vocabulario, baseline `heuristic` y degradación `heuristic_fallback` puntúan
`no`; contrato pleno puntúa `yes`.

### Implementation for User Story 3

- [x] T006 [US3] Implementar `domain_contract_and_strategy` en
  `evals/scorers/triage_scorers.py`: valida `severity` en los literales de `SeverityLevel` y
  `recommended_team` en `VALID_TEAMS` (importados del dominio, `data-model.md` §3) y
  `strategy == expectations["expected_agent_strategy"]`; el `rationale` distingue literal
  inválido, baseline heurístico y degradación a `heuristic_fallback`
- [x] T007 [P] [US3] Escribir en `tests/test_week4_triage_evals.py` las pruebas del scorer:
  salida con severidad o equipo fuera de vocabulario → `no`; estrategia `heuristic` o
  `heuristic_fallback` cuando se espera `langgraph_agent` → `no`; salida válida con estrategia
  agéntica → `yes`

**Checkpoint**: Ninguna corrida puede "ganar" degradándose ni violando el vocabulario.

---

## Phase 6: User Story 4 - Juez LLM de la justificación (Priority: P2)

**Goal**: El LLM-as-a-Judge parametrizado de la calidad del `rationale`.

**Independent Test**: `uv run pytest tests/test_week4_triage_evals.py -k judge` en verde:
construcción pura sin red, modelo `gemini:/<...>`, veredicto binario y agregación `mean`.

### Implementation for User Story 4

- [x] T008 [US4] Implementar `build_triage_rationale_judge(judge_model=None)` en
  `evals/scorers/triage_scorers.py` con `make_judge(name="triage_rationale_quality",
  instructions=..., model=f"gemini:/{model_name}", feedback_value_type=Literal["yes", "no"],
  generate_rationale_first=True)`, modelo desde `GEMINI_JUDGE_MODEL` (default
  `gemini-2.5-flash`), rúbrica de fundamentación en `inputs` y similares recuperados / ausencia
  de alucinaciones / coherencia con severidad y equipo (`research.md` §4), y
  `aggregations=["mean"]` fijado tras la construcción
- [x] T009 [P] [US4] Escribir en `tests/test_week4_triage_evals.py` las pruebas de construcción
  offline del juez: respeta `GEMINI_JUDGE_MODEL` (variable, argumento explícito y default), usa
  el formato `gemini:/<modelo>`, declara veredicto `yes`/`no` con `generate_rationale_first` y
  fija agregación `mean`; sin llamadas de red

**Checkpoint**: La calidad de la justificación es medible con un juez auditable.

---

## Phase 7: User Story 5 - Corrida comparativa reproducible (Priority: P2)

**Goal**: El runner que ejecuta ambas corridas nombradas en MLflow sobre `db-eval`.

**Independent Test**: `uv run pytest tests/test_week4_triage_evals.py` completo en verde y, en
vivo, `uv run --env-file .env python -m evals.run_triage_eval --skip-judge` imprime el resumen
comparativo de las dos corridas.

### Implementation for User Story 5

- [x] T010 [US5] Implementar `evals/run_triage_eval.py` replicando el patrón de
  `evals/run_dedup_eval.py` (`research.md` §5): `MLFLOW_TRACKING_URI` + experimento
  `incidentops-triage-evals`, autolog deshabilitado, rate limit de scorers por defecto,
  `prepare_eval_environment()` una sola vez, `build_predict_fn(classifier)` con firma
  `(incident_id, title, raw_text)` que devuelve el contrato completo
  (`data-model.md` §2), corridas nombradas `triage_rules_baseline`
  (`RuleBasedTriageClassifier()`) y `triage_langgraph_agent` (`LangGraphTriageAgent` con el
  almacén semántico del entorno), `--skip-judge`, resumen comparativo por consola y exit 1 con
  `error:` en `stderr` ante fallo de preparación
- [x] T011 [P] [US5] Escribir en `tests/test_week4_triage_evals.py` las pruebas offline del
  runner: carga del dataset como `inputs`/`expectations`, `build_predict_fn` con un doble del
  clasificador devuelve las 7 llaves del contrato (`data-model.md` §2) y `--skip-judge` excluye
  al juez de la lista de scorers; sin MLflow ni red

**Checkpoint**: La suite completa corre en vivo y se prueba offline.

---

## Phase 8: Polish & Cross-Cutting Concerns

**Purpose**: Verificación global, evidencia y documentación transversal

- [x] T012 Ejecutar `uv run ruff check src/ evals/ tests/` (*All checks passed!*) y
  `uv run pytest -v` (100 % `PASSED`, heredadas + dedup + triaje)
- [x] T013 Ejecutar la evaluación en vivo (`uv run --env-file .env python -m evals.run_triage_eval`)
  contra `db-eval` + MLflow, comparar las 4 métricas de ambas corridas en
  `http://localhost:5000` y generar `evals/triage_report.md` con
  `uv run --env-file .env python -m evals.inspect_eval --experiment incidentops-triage-evals --output evals/triage_report.md`
- [x] T014 Realizar la auditoría de calibración Humano-vs-Juez sobre los 10 `rationale` de
  `triage_langgraph_agent` (veredictos, matriz de confusión 2×2, acuerdo simple y κ de Cohen)
  y diligenciar `EVALS_LOG.md` en la raíz con la plantilla del taller y resultados reales
- [x] T015 Actualizar `AGENTS.md` con los comandos de la suite de triaje
  (`evals.run_triage_eval`, inspector) y la referencia al Principio VI / ADR-009
- [x] T016 Re-ejecutar `uv run python -m src.context_audit` y actualizar las tablas de tokens de
  `CONTEXT_LOG.md` (cambió `docs/adr/` con el ADR-009)

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: sin dependencias.
- **Foundational (Phase 2)**: sin tareas nuevas; los prerrequisitos ya existen.
- **User Stories (Phases 3–7)**: US1 (dataset) bloquea a US2/US3/US5 (los scorers y el runner
  consumen sus llaves); US2, US3 y US4 son independientes entre sí una vez existe el dataset.
- **Polish (Phase 8)**: depende de todas las historias completas.

### User Story Dependencies

- **US1 (P1)**: primera; define el contrato de datos.
- **US2 (P1)** / **US3 (P1)** / **US4 (P2)**: paralelizables tras US1 (archivos distintos:
  scorers vs pruebas).
- **US5 (P2)**: tras US1–US4 (el runner compone dataset + scorers + juez).

### Parallel Opportunities

- T002 y T003 (US1) pueden alternarse prueba-primero; T004/T005, T006/T007 y T008/T009 son
  parejas implementación/prueba paralelizables entre historias.

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1: verificación de prerrequisitos.
2. Phase 3: US1 (dataset + validación) → **MVP: el contrato de medición existe y valida**.

### Incremental Delivery

1. US1 → validar offline.
2. US2 + US3 (scorers deterministas) → validar con `--skip-judge`.
3. US4 (juez) → validar construcción offline.
4. US5 (runner) → corrida en vivo completa.
5. Polish: verificación global, MLflow, calibración y bitácora.

---

## Notes

- Ninguna tarea modifica `src/` (FR-008): la suite solo importa adaptadores existentes.
- Las pruebas de `tests/test_week4_triage_evals.py` se agrupan por historia pero viven en un
  solo archivo (entregable del taller).
- Commit por fase o grupo lógico; `uv run pytest` en verde antes de cada commit.
