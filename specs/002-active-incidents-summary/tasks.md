---
description: "Task list for feature implementation"
---

# Tasks: Resumen de incidentes activos (H002)

**Input**: Design documents from `/specs/002-active-incidents-summary/`

**Prerequisites**: plan.md (required), spec.md (required for user stories), research.md, data-model.md, contracts/

**Tests**: Incluidos por mandato de la constitución (Principio V: BDD obligatorio) y por directiva
explícita del equipo: `tests/test_spec_002_summary.py` con los 4 escenarios canónicos
(`test_bdd_*`) y la verificación de cumplimiento de `IncidentRepositoryPort`. Enfoque TDD: los
tests se escriben primero y fallan antes de implementar.

**Organization**: Tasks are grouped by user story to enable independent implementation and testing of each story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (e.g. US1, US2, US3)
- Include exact file paths in descriptions

## Path Conventions

- **Single project**: `src/`, `tests/` at repository root (estructura hexagonal de ADR-003;
  el legado del `src/` plano no se toca).

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Configuración de análisis estático de fronteras (Principio IV; research D6).

- [ ] T001 Añadir `[tool.ruff]` (`src = ["src"]`) y `[tool.ruff.lint]` (`select = ["E4", "E7", "E9", "F", "TID"]`, `ban-relative-imports = "parents"`) en `pyproject.toml`
- [ ] T002 [P] Crear `src/domain/ruff.toml` con `extend` hacia `pyproject.toml` y `TID251` (`banned-api`): `fastapi`, `typer`, `sqlite3`, `tiktoken`, `src.adapters`, `src.application`
- [ ] T003 [P] Crear `src/application/ruff.toml` con `extend` hacia `pyproject.toml` y `TID251`: `fastapi`, `typer`, `sqlite3`, `tiktoken`, `src.adapters`
- [ ] T004 [P] Crear `src/adapters/inbound/ruff.toml` con `extend` hacia `pyproject.toml` y `TID251`: `sqlite3` y los módulos concretos de `src.adapters.outbound` (accesibles solo vía `src.adapters.outbound.factory`)

**Checkpoint**: `uv run ruff check src/` en verde con la configuración jerárquica.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Puerto, adaptador outbound, factory y caso de uso compartido: el núcleo que las
cuatro historias observan (research D1–D5).

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [ ] T005 Crear `src/application/ports.py` con `IncidentRepositoryPort` (`typing.Protocol`, `@runtime_checkable`) declarando `save_incident`, `get_incident`, `find_open_duplicates`, `list_active_incidents` y `check_health` (research D4)
- [ ] T006 Crear `src/adapters/outbound/sqlite_repository.py` (y `src/adapters/outbound/__init__.py`) con `SQLiteIncidentRepository`: esquema `incidents` según `data-model.md` — `incidents.incident_id` (PK, ≤64), `incidents.title`, `incidents.component` (texto libre), `incidents.severity` (CHECK P0–P3), `incidents.status` (CHECK OPEN/IN_PROGRESS/ESCALATION_REQUIRED/RESOLVED, mayúsculas), `incidents.created_at`/`incidents.resolved_at` (ISO 8601), `incidents.duplicate_group_key` (base de H003) — con índice compuesto `(component, status)`, sin tabla `sla_policies`, consultas parametrizadas `?` y los cinco métodos del puerto; `list_active_incidents` usa la Opción A de ADR-001: `WHERE status IN ('OPEN','IN_PROGRESS','ESCALATION_REQUIRED')` y `LOWER(component) = LOWER(?)` solo con filtro
- [ ] T007 Crear `src/adapters/outbound/factory.py` con `create_repository()` que parsea `DATABASE_URL` (`sqlite:///:memory:` default; `sqlite:///<ruta>` para archivo; esquema desconocido → error explícito) y devuelve `SQLiteIncidentRepository`
- [ ] T008 Extender `src/application/services.py`: constructor `IncidentService(repository: IncidentRepositoryPort | None = None)` y `get_active_incidents_summary(component_filter, reference_time)` — valida `component_filter` vacío/solo espacios con `ValidationError("component", ...)` (data-model: filtro insensible a mayúsculas delegado al repositorio), acepta `reference_time` como cadena ISO 8601, `datetime` o `None` y valida el formato de la cadena con `ValidationError("reference_time", "debe estar en formato ISO 8601")` vía `datetime.fromisoformat` (stdlib; la validación vive solo en el caso de uso, FR-009), resuelve `reference_time=None` con `datetime.now()` en la capa de aplicación (research D3), exige repositorio (error explícito si falta), evalúa SLA solo con `evaluate_sla_status`, calcula `total_active`/`breached_count` sobre el subconjunto y ordena el detalle por severidad P0→P3 y antigüedad
- [ ] T009 [P] Extender `tests/conftest.py` con fixtures de almacenamiento aislado: repositorio `:memory:` vía `create_repository()`, `IncidentService(repository=...)` y siembra de incidentes de prueba
- [ ] T010 [P] Crear `tests/test_spec_002_summary.py` con la verificación de cumplimiento de `IncidentRepositoryPort` sobre `SQLiteIncidentRepository` (`isinstance` con `Protocol` `@runtime_checkable`)
- [ ] T011 [P] Extender `tests/test_architecture.py` con las reglas de `src/adapters/outbound/`: sin frameworks de transporte (fastapi/typer), implementa `IncidentRepositoryPort`, e inbound sin imports directos de módulos concretos de outbound (solo `src.adapters.outbound.factory`)

**Checkpoint**: Foundation ready — user story implementation can now begin in parallel.

---

## Phase 3: User Story 1 - Resumen de incidentes activos por HTTP (Priority: P1) 🎯 MVP

**Goal**: Consultar por HTTP el total de activos (`OPEN`, `IN_PROGRESS`,
`ESCALATION_REQUIRED`), el conteo de incumplidos y el detalle, excluyendo `RESOLVED`; el caso
vacío responde `200 OK` con ceros.

**Independent Test**: Con `TestClient`, `GET /api/v1/incidents/summary` contra un almacén
sembrado devuelve totales consistentes con el detalle y ningún `RESOLVED`; contra un almacén
vacío devuelve `{"total_active":0,"breached_count":0,"incidents":[]}` con estado 200. El
parámetro opcional `reference_time` (ISO 8601) permite evaluaciones reproducibles; un formato
inválido responde 422.

### Tests for User Story 1

> **NOTE**: Write these tests FIRST, ensure they FAIL before implementation

- [ ] T012 [P] [US1] Escribir `test_bdd_resumen_global_excluyendo_resueltos` en `tests/test_spec_002_summary.py`: dado un almacén con incidentes en `OPEN`, `IN_PROGRESS`, `ESCALATION_REQUIRED` y `RESOLVED`, al consultar el resumen sin filtro, el total activo cuenta solo los tres estados activos y ningún `RESOLVED` aparece (TestClient)
- [ ] T013 [P] [US1] Escribir `test_bdd_caso_vacio_responde_con_ceros` en `tests/test_spec_002_summary.py`: dado un almacén sin incidentes activos, la consulta responde `200 OK` con `total_active=0`, `breached_count=0`, `incidents=[]` (TestClient)

### Implementation for User Story 1

- [ ] T014 [US1] Añadir `ActiveIncidentItem` y `ActiveIncidentsSummaryResponse` en `src/adapters/inbound/api/schemas.py` según `data-model.md` — `ActiveIncidentItem.incident_id`, `.title`, `.component`, `.severity` (P0–P3), `.status` (estados activos), `.elapsed_minutes` (int), `.requires_escalation` (bool); `ActiveIncidentsSummaryResponse.total_active`, `.breached_count`, `.incidents` (contrato: `contracts/http.md`)
- [ ] T015 [US1] Implementar `GET /api/v1/incidents/summary` en `src/adapters/inbound/api/app.py`: construye `IncidentService(repository=create_repository())`, expone el query parameter opcional `reference_time` (cadena ISO 8601) pasándolo al caso de uso (FR-011; contrato: `contracts/http.md`), mapea el resultado del caso de uso a los esquemas de T014 y traduce `ValidationError` a `422` `application/problem+json` (mismo formato que el endpoint de triaje)

**Checkpoint**: User Story 1 fully functional — MVP desplegable (resumen global por HTTP).

---

## Phase 4: User Story 2 - Detalle operativo con escalamiento (Priority: P2)

**Goal**: Verificar que el detalle expone los siete campos con la semántica de SLA del dominio:
umbral preventivo 75 %, incumplimiento estricto, minutos por cobertura (24x7 vs hábiles) y
orden determinista.

**Independent Test**: Consultas con incidentes sembrados en distintas severidades, estados y
marcas de referencia devuelven `requires_escalation` y `elapsed_minutes` exactamente según las
reglas vigentes, con el detalle ordenado P0→P3 y, dentro de cada severidad, del más antiguo al
más reciente.

### Tests for User Story 2

> **NOTE**: Write these tests FIRST, ensure they FAIL before implementation

- [ ] T016 [P] [US2] Añadir a `tests/conftest.py` una fixture de siembra variada: severidades P0–P3, los tres estados activos, marcas de referencia alrededor del umbral del 75 % y del máximo de resolución, e incidentes `RESOLVED` de control
- [ ] T017 [P] [US2] Escribir `test_bdd_escalamiento_preventivo_al_75_por_ciento` y `test_bdd_incumplimiento_estricto` en `tests/test_spec_002_summary.py`: un incidente en el umbral sin incumplir requiere escalamiento; uno con `elapsed_minutes` igual al máximo NO está incumplido (se marca al superarlo)
- [ ] T018 [P] [US2] Escribir `test_bdd_minutos_por_cobertura_y_orden` en `tests/test_spec_002_summary.py`: P0/P1 consumen SLA 24x7 (reloj), P2/P3 solo hábiles L–V 08:00–18:00, y el detalle llega ordenado por severidad y antigüedad (TestClient)

### Implementation for User Story 2

- [ ] T019 [US2] Dejar en verde los tests T016–T018 ajustando, si revelan desviaciones, el mapeo `SLAEvaluation`→`ActiveIncidentItem` en `src/adapters/inbound/api/schemas.py`/`src/adapters/inbound/api/app.py` o el cálculo/orden en `src/application/services.py` (la semántica canónica vive en `src/domain/sla_calculator.py`: no duplicarla)

**Checkpoint**: User Stories 1 y 2 funcionan de forma independiente.

---

## Phase 5: User Story 3 - Filtro opcional por componente (Priority: P3)

**Goal**: Acotar el resumen por componente vía HTTP: coincidencia exacta insensible a
mayúsculas, totales recalculados sobre el subconjunto, sin coincidencias → ceros con 200, y
filtro vacío → `422`.

**Independent Test**: Con `TestClient`, `?component=DATABASE` coincide con incidentes de
`database`; un componente sin activos responde 200 con ceros; `?component=%20%20` responde 422
`application/problem+json` identificando el campo.

### Tests for User Story 3

> **NOTE**: Write these tests FIRST, ensure they FAIL before implementation

- [ ] T020 [P] [US3] Escribir `test_bdd_resumen_filtrado_por_componente` en `tests/test_spec_002_summary.py`: dado incidentes activos de varios componentes, al filtrar por uno, el detalle solo contiene incidentes de ese componente y los totales corresponden al subconjunto (TestClient)
- [ ] T021 [P] [US3] Escribir `test_bdd_filtro_insensible_y_validacion` en `tests/test_spec_002_summary.py`: `DATABASE` coincide con `database`; sin coincidencias → 200 con ceros; filtro vacío/solo espacios → 422 `application/problem+json`; `reference_time` con formato no ISO 8601 → 422 `application/problem+json` identificando el campo (TestClient)

### Implementation for User Story 3

- [ ] T022 [US3] Exponer el query parameter opcional `component` en `GET /api/v1/incidents/summary` de `src/adapters/inbound/api/app.py`, pasándolo al caso de uso y traduciendo su `ValidationError` a 422 (la comparación insensible vive en el repositorio, T006; el adaptador no replica reglas)

**Checkpoint**: User Stories 1–3 funcionan de forma independiente.

---

## Phase 6: User Story 4 - Paridad entre web y terminal (Priority: P2)

**Goal**: Subcomando CLI `summary` que imprime el mismo resumen en una línea JSON, con las
mismas opciones y paridad cuerpo a cuerpo con HTTP.

**Independent Test**: Con `CliRunner`, `summary` imprime exit 0 y una línea JSON idéntica al
cuerpo de `GET /api/v1/incidents/summary` para el mismo almacén, filtro y `reference_time`;
`--component "   "` sale con exit 1 y `error: component: no puede estar vacío` en `stderr`.

### Tests for User Story 4

> **NOTE**: Write these tests FIRST, ensure they FAIL before implementation

- [ ] T023 [P] [US4] Escribir `test_bdd_consulta_equivalente_por_cli` en `tests/test_spec_002_summary.py`: dado el mismo almacén y `reference_time`, la CLI (`CliRunner`) imprime exactamente los mismos totales y detalle que HTTP (TestClient), comparando cuerpo a cuerpo (paridad SC-002)
- [ ] T024 [P] [US4] Escribir `test_cli_errores_y_formato` en `tests/test_spec_002_summary.py`: salida exit 0 en una línea JSON; `--component` vacío → exit 1 con `error: component: ...` en `stderr`; `--reference-time` con formato no ISO 8601 → exit 1 con `error: reference_time: ...` en `stderr` (CliRunner)

### Implementation for User Story 4

- [ ] T025 [US4] Implementar el subcomando `summary` con opciones `--component` y `--reference-time` (ISO 8601) en `src/adapters/inbound/cli.py`: construye `IncidentService(repository=create_repository())`, imprime el JSON en una línea en `stdout` y traduce `ValidationError` a `stderr` con exit 1 (contrato: `contracts/cli.md`)

**Checkpoint**: Las cuatro historias funcionan de forma independiente; paridad completa.

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: Gobernanza documental y Definition of Done (research D8; constitución §3).

- [ ] T026 [P] Pasar ADR-001 de Propuesto a **Aceptado** en `docs/adr/001-optimizacion-consulta-incidentes.md`, con nota de que la optimización aterriza en `src/adapters/outbound/sqlite_repository.py` y el módulo legado queda congelado con su deuda documentada
- [ ] T027 [P] Actualizar `AGENTS.md`: comando `summary` de la CLI, endpoint `GET /api/v1/incidents/summary`, `DATABASE_URL` y la configuración Ruff jerárquica
- [ ] T028 Re-ejecutar `uv run python -m src.context_audit` y actualizar las tablas de tokens de `CONTEXT_LOG.md` (cambiaron `src/` y `docs/adr/`)
- [ ] T029 Escribir `test_rendimiento_resumen_10_mil_incidentes` en `tests/test_spec_002_summary.py`: siembra 10.000 incidentes en `:memory:` (mezcla de estados y componentes) y verifica que `get_active_incidents_summary` responde en menos de 2 segundos (SC-004), con y sin filtro por componente
- [ ] T030 Ejecutar la validación end-to-end de `specs/002-active-incidents-summary/quickstart.md` (suite, Ruff, prueba de arquitectura, smoke CLI y HTTP)
- [ ] T031 Verificar el Definition of Done completo: `uv run pytest` en verde, `uv run ruff check src/` en verde, `tests/test_architecture.py` en verde, ADR y constitución ciertos

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies — can start immediately.
- **Foundational (Phase 2)**: Depends on Phase 1 (Ruff vigente para validar fronteras desde el
  primer commit) — BLOCKS all user stories. Dentro de la fase: T005 → T006 → T007 (puerto antes
  que adaptador y factory); T008 tras T005; T009–T011 son paralelizables entre sí.
- **User Stories (Phases 3–6)**: All depend on Foundational completion. Pueden avanzar en
  paralelo (si hay capacidad) o en orden US1 → US2 → US3 → US4.
- **Polish (Phase 7)**: Depends on all user stories being complete.

### User Story Dependencies

- **User Story 1 (P1)**: Tras Foundational — sin dependencias de otras historias. Es el MVP.
- **User Story 2 (P2)**: Tras Foundational — observa el mismo caso de uso; sus tests usan la
  fixture de conftest (T009) y pueden extenderla (T016).
- **User Story 3 (P3)**: Tras Foundational — el filtro ya vive en el servicio (T008) y el
  repositorio (T006); solo añade la exposición HTTP y sus tests.
- **User Story 4 (P2)**: Tras Foundational — la paridad con filtro (T023) requiere T022 si se
  compara filtrado por HTTP; la paridad global solo requiere US1.

### Within Each User Story

- Tests MUST be written and FAIL before implementation.
- Esquemas antes de endpoints; caso de uso antes de adaptadores.
- Story complete before moving to next priority.

### Parallel Opportunities

- T002–T004 (tres `ruff.toml` independientes).
- T009–T011 tras T005–T008 (fixtures, test del puerto y prueba de arquitectura en archivos
  distintos).
- Dentro de cada historia, los tests marcados [P] (archivos distintos o funciones distintas del
  mismo archivo de pruebas).
- Con varios desarrolladores: US2, US3 y US4 en paralelo tras US1.

---

## Parallel Example: User Story 1

```bash
# Launch all tests for User Story 1 together:
Task: "T012 [P] [US1] test_bdd_resumen_global_excluyendo_resueltos en tests/test_spec_002_summary.py"
Task: "T013 [P] [US1] test_bdd_caso_vacio_responde_con_ceros en tests/test_spec_002_summary.py"

# Then implementation (sequential: schemas before endpoint):
Task: "T014 [US1] ActiveIncidentItem/ActiveIncidentsSummaryResponse en src/adapters/inbound/api/schemas.py"
Task: "T015 [US1] GET /api/v1/incidents/summary en src/adapters/inbound/api/app.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1: Setup (Ruff jerárquico).
2. Complete Phase 2: Foundational (puerto, adaptador SQLite, factory, caso de uso).
3. Complete Phase 3: User Story 1 (resumen global por HTTP).
4. **STOP and VALIDATE**: `uv run pytest tests/test_spec_002_summary.py` + smoke de
   `quickstart.md`.
5. Deploy/demo if ready.

### Incremental Delivery

1. Setup + Foundational → foundation ready.
2. US1 → resumen global por HTTP (MVP).
3. US2 → semántica del detalle verificada (75 %, estricto, coberturas, orden).
4. US3 → filtro por componente en HTTP.
5. US4 → CLI con paridad cuerpo a cuerpo.
6. Polish → ADR-001 Aceptado, `AGENTS.md`, `CONTEXT_LOG.md`, DoD completo.

### Parallel Team Strategy

With multiple developers:

1. Team completes Setup + Foundational together.
2. Once Foundational is done:
   - Developer A: US2 (tests de semántica del detalle)
   - Developer B: US3 (filtro HTTP)
   - Developer C: US4 (CLI y paridad)
3. Stories complete and integrate independently; Polish al final en conjunto.

---

## Notes

- [P] tasks = different files, no dependencies.
- [Story] label maps task to specific user story for traceability.
- TDD: los tests de cada historia se escriben primero y fallan antes de implementar.
- Commit after each task or logical group.
- El legado del `src/` plano (`incident_repository.py`, shims) no se toca: la deuda intencional
  se conserva y la optimización de ADR-001 aterriza en el adaptador nuevo.
- La semántica de SLA vive solo en `src/domain/sla_calculator.py`: ninguna tarea la duplica.
- Validación de entrada solo en `IncidentService` (FR-009): HTTP y CLI traducen, no replican.
