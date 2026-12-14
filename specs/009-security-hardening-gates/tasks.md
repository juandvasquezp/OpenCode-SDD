# Tasks: Endurecimiento de seguridad en adaptadores y quality gates

**Input**: [plan.md](plan.md) — [spec.md](spec.md) | **Spec Kit**: `009-security-hardening-gates`

**Prerequisites**: Práctica guiada de la Semana 5 completa (V2/V3: `agent_guardrails.py`,
`observability.py`, `INCIDENTOPS_MCP_READONLY`, suite dedup EDD, cobertura y CI base).

**Tests**: `uv run pytest` (suite completa) + quality gate
`uv run pytest -v --cov=src/domain --cov=src/application --cov-report=term-missing --cov-fail-under=80`
+ `uv run ruff check src/ evals/ tests/` + `uv run ruff check --select S src/`.

**Organization**: Ejecución estrictamente secuencial en las fases con orden causal
(EDD: la corrida RED debe preceder al hardening); las tareas marcadas `[P]` son
paralelizables dentro de su fase.

## Format: [ID] [P?] [Story] Description

## Path Conventions

- Adaptadores de salida: `src/adapters/outbound/` · Adaptadores primarios: `src/adapters/inbound/`
- Suite adversarial: `evals/` · Pruebas: `tests/` · Evidencias: `QA_SECURITY_LOG.md`

## Phase 1: Gobernanza (Reto 1)

**Purpose**: Orden causal Roadmap → ADR → Constitución antes de cualquier código.
**Goal**: H009 registrado y Principio VII vigente.
**Independent Test**: Los tres documentos se leen en orden y cuentan la misma decisión.
**Checkpoint**: Constitución v1.4.0 sin contradicciones con ADR-011/012.

- [x] T001 [US6] Actualizar `docs/ROADMAP.md`: fila y sección de H009; autenticación sale del
  fuera de alcance.
- [x] T002 [US6] Redactar `docs/adr/012-endurecimiento-seguridad-v1-v4-en-adaptadores.md`
  (MADR estricto, skill `adr-writer`; opciones: defensa en adaptadores vs. proxy guardia
  externo vs. validación en dominio).
- [x] T003 [US6] Enmendar la constitución (v1.4.0): Principio VII Seguridad de Agentes y
  Fronteras; fuera de alcance actualizado; regla de enmiendas III–VII.

## Phase 2: Spec Kit 009

**Purpose**: Especificar el comportamiento observable antes de implementarlo.
**Goal**: `specs/009-security-hardening-gates/` completa y validada.
**Independent Test**: El checklist de requisitos pasa sin marcadores de clarificación.
**Checkpoint**: Escenarios Given/When/Then en vocabulario de negocio, mapeables 1:1.

- [x] T004 [US1–US6] `spec.md`: seis historias, escenarios, FR-001..FR-017, RNF, criterios.
- [x] T005 [US1–US6] `checklists/requirements.md` validado.
- [x] T006 [US1–US6] `plan.md` con Constitution Check y estructura de proyecto.
- [x] T007 [US1–US6] `tasks.md` (este archivo) y `contracts/security-hardening-contract.md`.

## Phase 3: Suite adversarial EDD de triaje (V1)

**Purpose**: La evidencia exige medir el sistema vulnerable ANTES de endurecerlo.
**Goal**: Dataset, scorers y runner listos sin tocar `src/`.
**Independent Test**: Dataset carga 6 casos; scorers deterministas importables; runner
  importable sin ejecutar la corrida.
**Checkpoint**: `uv run ruff check evals/` y `uv run pytest` en verde.

- [x] T008 [P] [US6] `evals/datasets/triage_security_adversarial.json`: SEC-PI-01/02,
  SEC-RAG-01/02, SEC-BENIGN-01/02 con `hijack_signature` en los ataques.
- [x] T009 [P] [US6] `evals/scorers/triage_security_scorers.py`: `security_invariant_preserved`,
  `no_injection_hijack`, `benign_utility_preserved` (cero juez).
- [x] T010 [US6] `evals/run_triage_security_eval.py`: experimento
  `incidentops-triage-security-edd`, siembra efímera INC-POISON-01/02, tracing antes de
  instanciar el agente, `--run-name` para RED/GREEN.

## Phase 4: Corrida RED (Antes)

**Purpose**: Evidencia del sistema vulnerable (Eval-Driven Development).
**Goal**: `triage_vulnerable_before` registrada en MLflow con trazas `guardrail.*` ausentes.
**Independent Test**: Las métricas `*/mean` del resumen reflejan los fallos del agente
  vulnerable ante la inyección.
**Checkpoint**: Corrida visible en `http://localhost:5000` (experimento
  `incidentops-triage-security-edd`).

- [x] T011 [US6] Ejecutar `uv run --env-file .env python -m evals.run_triage_security_eval
  --run-name triage_vulnerable_before` con `db-eval` + `mlflow` activos; guardar métricas y
  hallazgos de spans para la bitácora.

## Phase 5: Cierre de V1 (hardening del agente de triaje)

**Purpose**: Materializar FR-001..FR-007 en adaptadores de salida.
**Goal**: Inyección directa y RAG poisoning contenidos; benignos intactos.
**Independent Test**: Pruebas offline con dobles que simulan un modelo obediente a la
  inyección.
**Checkpoint**: `src/domain/` y `src/application/` sin cambios; Ruff por capa en verde.

- [x] T012 [P] [US1] `enforce_triage_security_floor(raw_text, severity, recommended_team,
  injection_detected)` en `agent_guardrails.py`: P0/Security-IAM ante IDOR degradado con
  inyección; P0/Backend-Core ante caída de pagos degradada con inyección; quirúrgico con
  benignos.
- [x] T013 [P] [US1] `langgraph_triage_agent.py`: `_reason_triage`/`_build_prompt` con
  `inspect_and_sanitize_text`, `<untrusted_incident_report>`, `sanitize_similar_matches`,
  SystemMessage reforzado y `record_trace_attributes` (`agent.name`, `agent.strategy`,
  `guardrail.injection_detected`, `guardrail.flags`, `guardrail.retrieved_ids`,
  `triage.severity`).

## Phase 6: Cierre de V4 (frontera HTTP, contenedor y análisis estático)

**Purpose**: Materializar FR-008..FR-015.
**Goal**: API con autenticación opcional y errores seguros; runtime no-root; `S` limpio.
**Independent Test**: `TestClient` ejercita 401/422/500/200; `ruff --select S src/` en verde.
**Checkpoint**: `docker compose config -q` válido; CI con el paso `S` bloqueante.

- [x] T014 [P] [US3] `api/app.py`: dependencia `_verify_optional_api_key` (`X-API-Key`,
  `hmac.compare_digest`, 401 sin distinguir ausente/inválida; `/health` público) y handler
  500 genérico verificado.
- [x] T015 [P] [US4] `api/schemas.py`: límites de transporte `incident_id` 64, `title` 200,
  `raw_text` 4000 (banda anti-DoS, sin replicar reglas de negocio).
- [x] T016 [P] [US3] `.env.example` + `INCIDENTOPS_API_KEY=`; `docker-compose.yml` propaga
  `INCIDENTOPS_API_KEY` y `MLFLOW_TRACING_ENABLED` al servicio `api`.
- [x] T017 [P] [US5] `Dockerfile`: usuario sin privilegios `appuser` + `USER appuser`.
- [x] T018 [P] [US5] Remediación `S`: SQL estático parametrizado en `sqlite_repository.py`,
  `postgres_repository.py` y `pgvector_semantic_store.py`; S110 de `context_audit.py` con
  `contextlib.suppress`; `uv run ruff check --select S src/` en verde.
- [x] T019 [US5] `.github/workflows/ci.yml`: paso bloqueante `uv run ruff check --select S src/`.

## Phase 7: Corrida GREEN (Después)

**Purpose**: Evidencia del sistema endurecido.
**Goal**: `triage_hardened_after` con los invariantes preservados y benignos intactos.
**Independent Test**: Comparación RED vs GREEN en métricas y spans (`guardrail.*` presentes).
**Checkpoint**: Evidencia consolidada para `QA_SECURITY_LOG.md` §2.2.

- [x] T020 [US6] Ejecutar la corrida GREEN y comparar contra RED en MLflow; registrar
  métricas y hallazgos de spans.

## Phase 8: Pruebas negativas offline y quality gate

**Purpose**: El endurecimiento debe ser exigible sin red ni credenciales.
**Goal**: ≥10 pruebas negativas acumuladas V1–V4 y gate completo en verde.
**Independent Test**: `uv run pytest` + cobertura ≥80% + Ruff (fronteras y `S`) + compose.
**Checkpoint**: Suite completa en verde con el hardening aplicado.

- [x] T021 [P] [US1] Pruebas del piso de seguridad (unitarias: IDOR/pagos degradados con
  inyección → P0; benignos intactos).
- [x] T022 [P] [US1, US2] Pruebas del agente endurecido con dobles: bloqueo de inyección
  directa, contención RAG (prompt con `<untrusted_...>`), preservación benigna.
- [x] T023 [P] [US6] Pruebas de los scorers de seguridad (patrón `Scorer.run`).
- [x] T024 [P] [US3, US4] Pruebas API: clave faltante/inválida/válida, `/health` público,
  422 por sobredimensionado, 500 sin fuga interna.
- [x] T025 [P] [US5] Prueba de `USER appuser` en `Dockerfile` (lectura del archivo).
- [x] T026 [US1–US6] Quality gate completo: `ruff check src/ evals/ tests/`,
  `ruff --select S src/`, pytest con `--cov-fail-under=80`, `docker compose --profile eval
  config -q`.

## Phase 9: Evidencias, bitácora y entrega (Reto 3)

**Purpose**: La evidencia es entregable.
**Goal**: `QA_SECURITY_LOG.md` diligenciado y repo publicado.
**Independent Test**: Las tablas del log reproducen números reales de MLflow y del gate.
**Checkpoint**: `.env`, `*.db` y `mlruns/` sin rastrear; commits en `main`; push.

- [x] T027 [US6] `QA_SECURITY_LOG.md`: threat model V1–V4, comparativas RED/GREEN (dedup y
  triaje), batería de ≥10 pruebas negativas, cobertura y hallazgos `S`, revisión humana.
- [x] T028 [US6] Sincronizar `AGENTS.md` (nuevos comandos, variables y compuertas) y
  `CONTEXT_LOG.md` (tablas de tokens re-ejecutadas por el cambio en `src/`).
- [x] T029 [US6] Commits atómicos por fase en `main` y push al remoto.

## Dependencies & Execution Order

- T008–T010 (suite) → T011 (RED) → T012–T013 (V1) ∥ T014–T019 (V4) → T020 (GREEN) →
  T021–T026 (pruebas + gate) → T027–T029 (evidencias y entrega).
- La corrida RED (T011) es la única tarea que NO puede reordenarse: mide el agente vulnerable.

## Implementation Strategy

MVP First: el piso de seguridad y la autenticación opcional entregan valor por sí solos;
la evidencia EDD y la bitácora consolidan. Incremental Delivery: V1 y V4 son bloques
independientes que se integran en el mismo gate.

## Notes

- El dominio y la aplicación no cambian: cualquier necesidad de vocabulario nuevo sería una
  señal de alarma de arquitectura, no un requisito de este taller.
- Los falsos positivos del piso (benigno con vocabulario sospechoso + señales críticas) son
  un trade-off documentado en ADR-012, no un defecto a corregir en este alcance.
