---
description: "Task list template for feature implementation"
---

# Tasks: Ciclo de vida, duplicados y auditoría de SLA (H003)

**Input**: Design documents from `/specs/003-incident-lifecycle-sla/`

**Prerequisites**: plan.md (required), spec.md (required for user stories), research.md, data-model.md, contracts/

**Tests**: Incluidos por mandato explícito: la constitución (Principio V) exige escenarios BDD
antes de implementar y la dirección del equipo fijó `tests/test_spec_003_lifecycle_sla.py` con
los 5 escenarios canónicos vía `TestClient`/`CliRunner`. Cada prueba se escribe PRIMERO y debe
fallar antes de su implementación.

**Organization**: Tasks are grouped by user story to enable independent implementation and testing of each story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (e.g., US1, US2, US3)
- Include exact file paths in descriptions

## Path Conventions

- **Single project**: `src/`, `tests/` at repository root (estructura hexagonal existente; ver
  plan.md §Project Structure)

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Verificar la línea base antes de tocar nada

- [X] T001 Verificar línea base en verde antes de empezar: `uv run pytest` y `uv run ruff check src/` sin cambios; cualquier rojo se resuelve antes de continuar (DoD de la constitución)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Entidad, normalización temporal, puerto y persistencia que TODAS las historias necesitan

⚠️ CRITICAL: No user story work can begin until this phase is complete

- [X] T002 [P] Extender `Incident` en `src/domain/models.py`: añadir `recommended_team: Optional[TeamName] = None` y `duplicate_group_key: Optional[str] = None` al final de la dataclass, tras `resolved_at` (research D1; data-model.md, `Incident.recommended_team` y `Incident.duplicate_group_key`). Los defaults `None` preservan todos los constructores existentes (siembras, casos de `sla_calculator`, legado congelado)
- [X] T003 [P] Añadir helper público `normalize_timestamps(created_at, reference_time)` en `src/domain/sla_calculator.py`: ambas naive o ambas aware → tal cual; exactamente una aware → la naive se interpreta como UTC (`timezone.utc`). Aplicarlo al inicio de `evaluate_sla_status` sin cambiar su firma ni sus reglas (research D2). Solo stdlib
- [X] T004 [P] Ajustar el puerto en `src/application/ports.py`: `save_incident(incident: Incident) -> None` persiste los campos de la entidad; el parámetro `duplicate_group_key` desaparece (research D5; verificado: ningún caller lo usa)
- [X] T005 Extender `SQLiteIncidentRepository` en `src/adapters/outbound/sqlite_repository.py` (research D5/D7/D9; data-model.md §Persistencia, tabla `incidents`): columna `recommended_team TEXT NULL` en `_SCHEMA` + migración guardada en `__init__` (`PRAGMA table_info(incidents)` y `ALTER TABLE incidents ADD COLUMN recommended_team TEXT` si falta), índice `CREATE INDEX IF NOT EXISTS idx_incidents_dup_key ON incidents (duplicate_group_key, status)`, `_SELECT_COLUMNS` y `_row_to_incident` con los campos nuevos, `save_incident` persistiendo `recommended_team`/`duplicate_group_key` desde la entidad, y `find_open_duplicates` con `ORDER BY created_at ASC` (más antiguo primero). Depende de T002 y T004
- [X] T006 [P] Añadir fixtures compartidas en `tests/conftest.py` (research D11): `lifecycle_service` (servicio con repositorio `:memory:`), `lifecycle_client` (`TestClient(create_app(service=...))`), `lifecycle_cli_app` (`create_cli(service=...)`) y un helper de siembra de duplicados (incidente abierto + resuelto con la misma `duplicate_group_key`, usando los campos nuevos de `Incident`). Depende de T002

**Checkpoint**: Foundation ready - user story implementation can now begin in parallel

---

## Phase 3: User Story 1 - Creación persistente del incidente (Priority: P1) 🎯 MVP

**Goal**: `POST /api/v1/incidents` (201) y CLI `create` clasifican, persisten y confirman la creación con `is_duplicate=false` y `duplicate_of=[]`; entradas inválidas rechazadas sin almacenar; id existente → conflicto; id omitido → autogenerado `INC-<HEX8>`

**Independent Test**: Crear un incidente por HTTP y por CLI contra un almacén `:memory:` y verificar `201`/JSON con clasificación completa, `is_duplicate=false`, `duplicate_of=[]`, y que `show`-consulta posterior lo encuentra; durabilidad entre sesiones con `DATABASE_URL=sqlite:///<archivo>` (quickstart.md §5)

### Tests for User Story 1

> **NOTE**: Write these tests FIRST, ensure they FAIL before implementation

- [X] T007 [P] [US1] `test_bdd_creacion_inicial_sin_duplicados_previos` en `tests/test_spec_003_lifecycle_sla.py`: almacén limpio → `POST /api/v1/incidents` responde `201` con clasificación completa (severidad, componente, equipo, clave, `rationale` no vacío), `is_duplicate=false`, `duplicate_of=[]` (spec US1-esc1; contracts/http.md §1)
- [X] T008 [US1] Pruebas complementarias de US1 en `tests/test_spec_003_lifecycle_sla.py`: `title`/`raw_text` vacíos o de solo espacios → `422 problem+json` (HTTP) y exit 1 con `error: <campo>: ...` (CLI) sin almacenar nada (spec US1-esc4); `incident_id` omitido → autogenerado con formato `INC-<HEX8>` (spec US1-esc2); `incident_id` existente → `409`/exit 1 con el existente intacto (spec US1-esc6); reporte sin regla de triaje → error explícito sin almacenar (spec US1-esc5); durabilidad entre sesiones (SC-001/US1-esc2): crear con un servicio sobre `DATABASE_URL=sqlite:///<tmp_path>` y verificar desde una segunda instancia que el registro sobrevive al proceso que lo creó; creación directa con `status=RESOLVED` → permitida, sin marca de resolución y nunca contada como duplicado abierto (caso borde del spec)

### Implementation for User Story 1

- [X] T009 [US1] Implementar `create_incident` en `src/application/services.py` (research D3/D4): validación concentrada en el caso de uso — `title` no vacío tras `strip()` y ≤ 256 caracteres, `raw_text` no vacío y ≤ 8.000, `incident_id` provisto no vacío y ≤ 64 o autogenerado `INC-` + `secrets.token_hex(4).upper()` con verificación de unicidad vía `get_incident` (máx. 5 intentos), `created_at` opcional ISO 8601 o instante actual, `status` default `OPEN` validado contra el vocabulario cerrado (data-model.md, `Incident.title`, `Incident.raw_text`, `Incident.incident_id`, `Incident.created_at`, `Incident.status`); conflicto → nueva `IncidentAlreadyExistsError`; clasificación vía `classify_incident_report`, persistencia vía `save_incident`, respuesta `dict` con clasificación completa + `is_duplicate=False` + `duplicate_of=[]` (la detección de duplicados llega en US2). Depende de T005
- [X] T010 [P] [US1] Añadir `CreateIncidentRequest` y `IncidentCreatedResponse` en `src/adapters/inbound/api/schemas.py` (research D10): entrada con `str` planos según data-model.md, `CreateIncidentRequest.title`, `CreateIncidentRequest.raw_text`, `CreateIncidentRequest.incident_id`, `CreateIncidentRequest.created_at`, `CreateIncidentRequest.status` (default `"OPEN"`) — sin `Literal` ni validadores Pydantic de negocio; respuesta con los 12 campos de data-model.md, `IncidentCreatedResponse.incident_id`, `.title`, `.component`, `.severity`, `.status`, `.recommended_team`, `.duplicate_group_key`, `.rationale`, `.consistency_ratio`, `.created_at`, `.is_duplicate`, `.duplicate_of`
- [X] T011 [US1] Añadir ruta `POST /api/v1/incidents` en `src/adapters/inbound/api/app.py`: `201 Created` con el cuerpo de `IncidentCreatedResponse`; registrar handler de `IncidentAlreadyExistsError` → `409` `application/problem+json` tipo `urn:incidentops:problem:incident-conflict` (contracts/http.md §Errores). Depende de T009 y T010
- [X] T012 [P] [US1] Añadir subcomando `create` en `src/adapters/inbound/cli.py`: opciones `--title`, `--raw-text`, `--incident-id`, `--created-at`, `--status`; éxito → una línea JSON en `stdout` idéntica al cuerpo HTTP (contracts/cli.md §1); `ValidationError` e `IncidentAlreadyExistsError` → `error: <campo>: <mensaje>` en `stderr` con exit 1. Depende de T009

**Checkpoint**: US1 funcional y verificable de forma independiente (MVP: creación persistente)

---

## Phase 4: User Story 2 - Aviso de duplicado equivalente abierto (Priority: P1)

**Goal**: La creación advierte equivalentes abiertos: `is_duplicate=true` con `duplicate_of` listando todos los equivalentes no resueltos del más antiguo al más reciente; `RESOLVED` nunca genera aviso

**Independent Test**: Sembrar un incidente abierto y uno resuelto con la misma clave de agrupación (helper de T006), crear un reporte equivalente y verificar `201` con `is_duplicate=true`, el id del abierto (no del resuelto) en `duplicate_of`, y orden más antiguo→más reciente con dos abiertos

### Tests for User Story 2

- [X] T013 [US2] `test_bdd_deteccion_de_duplicado_abierto` en `tests/test_spec_003_lifecycle_sla.py`: equivalente abierto → `201` con `is_duplicate=true` y el id previo en `duplicate_of`; equivalente `RESOLVED` → `is_duplicate=false`, `duplicate_of=[]`; dos abiertos de distinta antigüedad → ambos listados del más antiguo al más reciente (spec US2-esc1/2/4)

### Implementation for User Story 2

- [X] T014 [US2] Conectar la detección de duplicados en `create_incident` (`src/application/services.py`, research D7): tras la guarda de conflicto, `find_open_duplicates(duplicate_group_key)`, excluir el propio `incident_id`, mapear a identificadores y derivar `is_duplicate = len(duplicate_of) > 0`; sustituye los valores fijos de US1 en la respuesta. Los adaptadores no cambian: `is_duplicate`/`duplicate_of` ya viajan en el contrato desde T010. Depende de T009

**Checkpoint**: US1 y US2 verificables de forma independiente (creación + deduplicación)

---

## Phase 5: User Story 3 - Auditoría de SLA reproducible (Priority: P2)

**Goal**: `GET /api/v1/incidents/{incident_id}/sla` y CLI `sla` evalúan el SLA para una referencia pasada o presente, deterministas; `404` por id inexistente; `422` por referencia anterior a la creación

**Independent Test**: Crear un incidente P2 con `created_at=2026-11-06T17:00:00` y auditar con `reference_time=2026-11-09T09:00:00` → exactamente `elapsed_minutes=120`, `allowed_minutes=480`, `remaining_minutes=360`, `is_breached=false`, `requires_escalation=false`; repetir produce idéntico; id inexistente → `404`/exit 1; referencia `2020-01-01T00:00:00` → `422`/exit 1

### Tests for User Story 3

- [X] T015 [US3] Pruebas de US3 en `tests/test_spec_003_lifecycle_sla.py` (spec US3-esc1..6): `test_bdd_auditoria_determinista_horario_habil` (P2 viernes→lunes con los valores exactos 120/480/360/false/false), `test_bdd_auditoria_id_inexistente` (`404` problem+json / exit 1), `test_bdd_auditoria_referencia_anterior_a_creacion` (`422` / exit 1)

### Implementation for User Story 3

- [X] T016 [US3] Implementar `evaluate_incident_sla` y `IncidentNotFoundError` en `src/application/services.py` (research D6): resolver `reference_time` (None → `datetime.now()`; cadena → `fromisoformat` con `ValidationError` de formato, patrón D3 de H002), leer `get_incident` (`None` → `IncidentNotFoundError`), pre-chequear con `normalize_timestamps` (T003): referencia anterior a `created_at` → `ValidationError("reference_time", "no puede ser anterior a la creación del incidente")`; devolver el `dict` de la evaluación del dominio (`evaluate_sla_status`), única fuente de minutos/incumplimiento/escalamiento. Depende de T003
- [X] T017 [P] [US3] Añadir `SLAEvaluationResponse` en `src/adapters/inbound/api/schemas.py` con los campos de data-model.md, `SLAEvaluationResponse.incident_id`, `.severity`, `.elapsed_minutes`, `.allowed_minutes`, `.remaining_minutes`, `.is_breached`, `.requires_escalation`
- [X] T018 [US3] Añadir ruta `GET /api/v1/incidents/{incident_id}/sla` en `src/adapters/inbound/api/app.py` con query param opcional `reference_time`; registrar handler de `IncidentNotFoundError` → `404` `application/problem+json` tipo `urn:incidentops:problem:incident-not-found` (contracts/http.md §2). Depende de T016 y T017
- [X] T019 [P] [US3] Añadir subcomando `sla` en `src/adapters/inbound/cli.py`: opciones `--incident-id`, `--reference-time`; éxito → una línea JSON idéntica al cuerpo HTTP; `ValidationError` e `IncidentNotFoundError` → `error: <campo>: <mensaje>` en `stderr` con exit 1 (contracts/cli.md §2). Depende de T016

**Checkpoint**: US1+US2+US3 verificables de forma independiente (creación, deduplicación, auditoría)

---

## Phase 6: User Story 5 - Paridad entre web y terminal (Priority: P2)

**Goal**: Las mismas capacidades por HTTP y CLI: cuerpos idénticos campo por campo para el mismo almacén y parámetros; solo cambian serialización de errores, códigos de salida y formato

**Independent Test**: Inyectar el mismo `lifecycle_service` en `create_app` y `create_cli`, ejecutar `create` y `sla` por ambas interfaces y comparar los cuerpos JSON campo por campo (patrón de `test_spec_002_summary.py`)

### Tests for User Story 5

- [X] T020 [US5] `test_bdd_operacion_equivalente_cli` en `tests/test_spec_003_lifecycle_sla.py` (spec US5-esc1/2; research D11): mismo servicio inyectado en ambos adaptadores; `create` por HTTP y por CLI → mismos cuerpos (clasificación, estado, `is_duplicate`, `duplicate_of`); `sla` con referencia fija por ambas → misma evaluación campo por campo
- [X] T021 [US5] Pruebas de formato de error por CLI en `tests/test_spec_003_lifecycle_sla.py`: `create` con `--title "   "` → exit 1 con `error: title: no puede estar vacío` en `stderr`; `sla` con id inexistente → exit 1 con `error: incident_id: no existe el incidente`; `sla` con referencia anterior a la creación → exit 1 con `error: reference_time: ...` (contracts/cli.md §Errores)

**Checkpoint**: Paridad verificada; sin tareas de implementación propias (ambos adaptadores ya delegan en el mismo `IncidentService`); cualquier divergencia detectada se corrige en el adaptador responsable, nunca duplicando reglas

---

## Phase 7: User Story 4 - Ciclo de vida consultable (Priority: P3)

**Goal**: `GET /api/v1/incidents/{incident_id}` y CLI `show` devuelven el ciclo de vida del incidente (estado, clasificación, marcas de tiempo); `404` si no existe

**Independent Test**: Crear un incidente y consultarlo por identificador desde ambas interfaces: estado, severidad, componente, equipo recomendado, clave de agrupación y marca de creación intactos; id inexistente → `404`/exit 1

### Tests for User Story 4

- [X] T022 [US4] `test_bdd_consulta_ciclo_de_vida` en `tests/test_spec_003_lifecycle_sla.py` (spec US4-esc1/2): `GET /{id}` y `show` devuelven los 9 campos de `IncidentDetailResponse` (data-model.md §DTOs); id inexistente → `404` problem+json / exit 1

### Implementation for User Story 4

- [X] T023 [US4] Implementar `get_incident_lifecycle` en `src/application/services.py` (research D8): validar `incident_id`, leer `get_incident`, `None` → `IncidentNotFoundError` (reutiliza la excepción de T016); devolver el `dict` del ciclo de vida. Depende de T016
- [X] T024 [P] [US4] Añadir `IncidentDetailResponse` en `src/adapters/inbound/api/schemas.py` con los campos de data-model.md, `IncidentDetailResponse.incident_id`, `.title`, `.component`, `.severity`, `.status`, `.recommended_team`, `.duplicate_group_key`, `.created_at`, `.resolved_at`
- [X] T025 [US4] Añadir ruta `GET /api/v1/incidents/{incident_id}` en `src/adapters/inbound/api/app.py` (contracts/http.md §3); el handler de `IncidentNotFoundError` ya existe desde T018. Depende de T023 y T024
- [X] T026 [P] [US4] Añadir subcomando `show` en `src/adapters/inbound/cli.py`: opción `--incident-id`; éxito → una línea JSON idéntica al cuerpo HTTP; no encontrado → exit 1 (contracts/cli.md §3). Depende de T023

**Checkpoint**: Todas las historias completas y verificables de forma independiente

---

## Phase 8: Polish & Cross-Cutting Concerns

**Purpose**: Gobernanza documental y Definition of Done (constitución §3; research D12)

- [X] T027 [P] Actualizar `AGENTS.md`: documentar `POST /api/v1/incidents`, `GET /api/v1/incidents/{incident_id}/sla`, `GET /api/v1/incidents/{incident_id}` y los subcomandos `create`, `sla`, `show` con sus errores 422/404/409
- [X] T028 [P] Re-medir tokens con `uv run python -m src.context_audit` y actualizar las tablas de `CONTEXT_LOG.md` (cambió `src/`; las tablas son mediciones reales, no estimaciones)
- [X] T029 Ejecutar la validación end-to-end de `specs/003-incident-lifecycle-sla/quickstart.md` (suite, fronteras, CLI, HTTP, durabilidad con `DATABASE_URL` de archivo)
- [X] T030 Cierre DoD: `uv run pytest` en verde (incluye los 5 escenarios BDD canónicos), `uv run ruff check src/` en verde y `tests/test_architecture.py` en verde; sin ADR nuevo ni enmienda a la constitución

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: Sin dependencias — empezar inmediatamente
- **Foundational (Phase 2)**: Depende de Phase 1 — BLOQUEA todas las historias (entidad, normalización, puerto y persistencia son base común)
- **User Stories (Phases 3–7)**: Todas dependen de Phase 2; luego en orden de prioridad US1 → US2 → US3 → US5 → US4
- **Polish (Phase 8)**: Depende de todas las historias completas

### User Story Dependencies

- **US1 (P1)**: Tras Phase 2, sin dependencias de otras historias — MVP
- **US2 (P1)**: Depende de US1 (conecta la detección sobre `create_incident` ya existente)
- **US3 (P2)**: Tras Phase 2 es independiente de US1/US2 (solo lee), pero sus pruebas de extremo a extremo siembran con `create`
- **US5 (P2)**: Depende de US1–US3 (compara las salidas de `create` y `sla` entre interfaces)
- **US4 (P3)**: Depende de T016 (`IncidentNotFoundError`); independiente del resto

### Within Each User Story

- Pruebas PRIMERO (deben fallar antes de la implementación — Principio V)
- Servicio antes que adaptadores; esquemas antes que rutas
- Los tests de `tests/test_spec_003_lifecycle_sla.py` comparten archivo: las tareas de pruebas (T007/T008, T013, T015, T020/T021, T022) se serializan entre sí, aunque las historias avancen en paralelo en sus tareas de implementación

### Parallel Opportunities

- Phase 2: T002, T003 y T004 en paralelo (archivos distintos: `models.py`, `sla_calculator.py`, `ports.py`); T006 en paralelo con T005
- US1: T007 y T010 en paralelo (test vs esquemas); T012 en paralelo con T011 (`cli.py` vs `app.py`)
- US3: T017 en paralelo con T016; T019 en paralelo con T018
- US4: T024 en paralelo con T023; T026 en paralelo con T025
- Polish: T027 y T028 en paralelo (documentos distintos)

---

## Parallel Example: User Story 1

```bash
# Tras Phase 2, en paralelo (archivos distintos):
Task: "T007 [P] [US1] test_bdd_creacion_inicial_sin_duplicados_previos en tests/test_spec_003_lifecycle_sla.py"
Task: "T010 [P] [US1] CreateIncidentRequest/IncidentCreatedResponse en src/adapters/inbound/api/schemas.py"

# Luego, en paralelo (tras T009):
Task: "T011 [US1] POST /api/v1/incidents en src/adapters/inbound/api/app.py"
Task: "T012 [P] [US1] Subcomando create en src/adapters/inbound/cli.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1: Setup (línea base en verde)
2. Complete Phase 2: Foundational (CRITICAL — bloquea todas las historias)
3. Complete Phase 3: User Story 1 (creación persistente con 201/JSON)
4. **STOP and VALIDATE**: `uv run pytest` con los tests de US1 en verde; validar durabilidad con `DATABASE_URL` de archivo
5. Demo si está listo

### Incremental Delivery

1. Setup + Foundational → base lista
2. US1 → MVP (crear persistente)
3. US2 → deduplicación operativa sobre el MVP
4. US3 → auditoría de SLA determinista
5. US5 → paridad verificada cuerpo a cuerpo
6. US4 → consulta individual del ciclo de vida
7. Polish → DoD completo (AGENTS.md, CONTEXT_LOG.md, quickstart, suite verde)

### Parallel Team Strategy

1. El equipo completa Setup + Foundational junto
2. Tras Phase 2: Developer A → US1; al terminar US1, B → US2 y C → US3 en paralelo (C solo necesita Phase 2 para el servicio)
3. US5 y US4 cierran en paralelo con sus dependencias resueltas

---

## Notes

- [P] tasks = different files, no dependencies
- [Story] label maps task to specific user story for traceability
- Cada historia es completable y verificable de forma independiente; los checkpoints permiten parar a validar
- Las pruebas se escriben primero y fallan antes de implementar (constitución, Principio V; skill `bdd-acceptance`)
- Commit tras cada tarea o grupo lógico
- Evitar: tareas vagas, conflictos de mismo archivo (los tests comparten `tests/test_spec_003_lifecycle_sla.py`), dependencias cruzadas que rompan la independencia
- El legado del `src/` plano no se toca; `evaluate_sla_status` no cambia de firma; `sqlite3` solo en `src/adapters/outbound/`
