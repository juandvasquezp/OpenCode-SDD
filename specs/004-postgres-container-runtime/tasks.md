---
description: "Task list template for feature implementation"
---

# Tasks: Runtime en contenedores con PostgreSQL y chequeo de salud real (H004)

**Input**: Design documents from `/specs/004-postgres-container-runtime/`

**Prerequisites**: plan.md (required), spec.md (required for user stories), research.md,
data-model.md, contracts/

**Tests**: Incluidos por mandato explícito: la constitución (Principio V) exige escenarios BDD
antes de implementar y la dirección del equipo fijó `tests/test_spec_004_runtime_health.py` con
los escenarios canónicos vía `TestClient`/`CliRunner`, sin daemon Docker ni PostgreSQL levantado
(RNF-002). Cada prueba se escribe PRIMERO y debe fallar antes de su implementación.

**Organization**: Tasks are grouped by user story to enable independent implementation and testing
of each story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (e.g., US1, US2, US3)
- Include exact file paths in descriptions

## Path Conventions

- **Single project**: `src/`, `tests/` at repository root (estructura hexagonal existente; ver
  plan.md §Project Structure). Los archivos de orquestación (`Dockerfile`, `.dockerignore`,
  `docker-compose.yml`) viven en la raíz del repositorio.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Línea base en verde y dependencia nueva declarada antes de tocar código

- [x] T001 Verificar línea base en verde antes de empezar: `uv run pytest` y `uv run ruff check
  src/` sin cambios; cualquier rojo se resuelve antes de continuar (DoD de la constitución)
- [x] T002 Declarar la dependencia del driver PostgreSQL: `uv add "psycopg[binary]"` desde la raíz
  del repo (primera tarea de implementación; ADR-004). Verificar que `uv run pytest` sigue en verde
  tras `uv sync` (la dependencia aún no se importa en ningún módulo)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Caso de uso de salud, infraestructura de pruebas y puertas de fronteras que TODAS las
historias necesitan

⚠️ CRITICAL: No user story work can begin until this phase is complete

- [x] T003 Implementar `IncidentService.check_health() -> bool` en `src/application/services.py`
  (research D5): valida el repositorio inyectado (`RepositoryNotConfiguredError` si falta, patrón
  de los demás casos de uso) y delega en `self.repository.check_health()`; sin caché (FR-005) y sin
  importar `psycopg` ni `sqlite3` (el puerto ya declara el método desde H002:
  `src/application/ports.py` queda intacto)
- [x] T004 [P] Añadir fixtures compartidas en `tests/conftest.py` (research D9): `health_service`
  (servicio con repositorio `:memory:` vía `create_repository()`), `health_client`
  (`TestClient(create_app(service=...))`), `health_cli_app` (`create_cli(service=...)`) y un doble
  no-disponible (clase de prueba que implementa `IncidentRepositoryPort` con `check_health()`
  retornando `False`, configurable para alternar entre llamadas) con sus fixtures
  `unhealthy_service`/`unhealthy_client`/`unhealthy_cli_app`
- [x] T005 [P] Recalibrar la prueba de arquitectura en `tests/test_architecture.py` (research D8):
  añadir `psycopg` al conjunto `FRAMEWORKS` que el dominio veta y permitirlo exclusivamente en
  `test_outbound_solo_stdlib_dominio_y_aplicacion` mediante un conjunto explícito de drivers de
  salida (`{"psycopg"}` junto a la stdlib); la prueba de la aplicación ya lo rechaza (no es stdlib)
  y la de inbound ya veta todo módulo de `src.adapters.outbound` distinto de `factory`. Ambas
  puertas siguen en verde con el código actual
- [x] T006 [P] Recalibrar `ruff.toml` jerárquico (research D8): añadir `"psycopg"` a `banned-api`
  de `src/domain/ruff.toml` y `src/application/ruff.toml` (mismo mensaje que `sqlite3`), y en
  `src/adapters/inbound/ruff.toml` banear `"psycopg"` y
  `"src.adapters.outbound.postgres_repository"` (paridad con el baneo del repositorio SQLite
  concreto). Verificar `uv run ruff check src/` en verde

**Checkpoint**: Foundation ready - user story implementation can now begin in parallel

---

## Phase 3: User Story 1 - Chequeo de salud de conectividad real (Priority: P1) 🎯 MVP

**Goal**: `GET /health` y CLI `health` responden `{"status": "ok", "database": "connected"}` solo
después de ejecutar un `SELECT 1` real contra el motor activo (SQLite `:memory:` en pruebas)

**Independent Test**: Levantar la aplicación contra SQLite `:memory:`, consultar `GET /health` y
CLI `health`, y verificar `200 OK` / exit 0 con el cuerpo exacto `{"status": "ok", "database":
"connected"}` (contracts/http.md §1, contracts/cli.md §1)

### Tests for User Story 1

> **NOTE**: Write these tests FIRST, ensure they FAIL before implementation

- [x] T007 [US1] `test_bdd_chequeo_salud_ok_sqlite_memory` en
  `tests/test_spec_004_runtime_health.py`: almacén SQLite `:memory:` accesible → `GET /health`
  responde `200 OK` con exactamente `{"status": "ok", "database": "connected"}` y `Content-Type:
  application/json` (spec US1-esc1/2; contracts/http.md §1)
- [x] T008 [US1] `test_bdd_cli_health_ok` en `tests/test_spec_004_runtime_health.py`: mismo almacén
  → CLI `health` termina exit 0 e imprime una línea JSON en `stdout` con `{"status": "ok",
  "database": "connected"}` (spec US1-esc1/2; contracts/cli.md §1)

### Implementation for User Story 1

- [x] T009 [P] [US1] Añadir `HealthResponse` en `src/adapters/inbound/api/schemas.py` (research D6;
  data-model.md §DTOs): campos `status: str` y `database: str`; sin validadores de negocio (el
  chequeo no recibe entradas)
- [x] T010 [US1] Añadir ruta `GET /health` en `src/adapters/inbound/api/app.py` (fuera del prefijo
  `/api/v1/`: telemetría operativa): llama `incident_service.check_health()` y con `True` responde
  `200 OK` con `{"status": "ok", "database": "connected"}` (`HealthResponse`, `application/json`,
  sin caché: verificación en vivo por consulta). Depende de T003 y T009
- [x] T011 [P] [US1] Añadir subcomando `health` en `src/adapters/inbound/cli.py` (sin opciones):
  llama `incident_service.check_health()` y con `True` imprime una línea JSON en `stdout` idéntica
  al cuerpo HTTP y termina exit 0 (contracts/cli.md §1). Depende de T003

**Checkpoint**: US1 funcional y verificable de forma independiente (MVP: chequeo de salud real en
verde)

---

## Phase 4: User Story 2 - Señal honesta ante fallo de conectividad (Priority: P1)

**Goal**: Con el adaptador de persistencia no-disponible (`check_health()` falso), `GET /health`
responde `503` con `{"status": "error", "database": "unavailable"}` y CLI `health` termina con exit
1

**Independent Test**: Inyectar el doble no-disponible de T004 en ambos adaptadores y verificar `503
Service Unavailable` con el cuerpo exacto por HTTP y exit 1 con la misma línea JSON por CLI
(contracts/http.md §1, contracts/cli.md §1)

### Tests for User Story 2

> **NOTE**: Write these tests FIRST, ensure they FAIL before implementation

- [x] T012 [US2] `test_bdd_health_no_disponible_503` en `tests/test_spec_004_runtime_health.py`:
  doble con `check_health()` falso → `GET /health` responde `503 Service Unavailable` con
  exactamente `{"status": "error", "database": "unavailable"}` (JSON plano, no
  `application/problem+json`) (spec US2-esc1; FR-002)
- [x] T013 [US2] `test_bdd_cli_health_fallo_exit_1` y prueba de no-caché en
  `tests/test_spec_004_runtime_health.py`: doble falso → CLI `health` termina exit 1 imprimiendo
  `{"status": "error", "database": "unavailable"}` en `stdout` (spec US2-esc2); además, un doble
  que alterna `True`→`False` entre consultas produce `200` y luego `503` en llamadas consecutivas:
  la verificación es en vivo, sin caché (spec FR-005, caso borde del spec)

### Implementation for User Story 2

- [x] T014 [US2] Completar la rama negativa de `GET /health` en `src/adapters/inbound/api/app.py`:
  `check_health()` falso → `503 Service Unavailable` con `{"status": "error", "database":
  "unavailable"}` (JSON plano; el fallo de salud no es validación ni recurso, así que NO usa
  `application/problem+json`). Depende de T010
- [x] T015 [P] [US2] Completar la rama negativa del subcomando `health` en
  `src/adapters/inbound/cli.py`: `check_health()` falso → imprime la misma línea JSON `{"status":
  "error", "database": "unavailable"}` en `stdout` y termina exit 1 (el cuerpo se conserva por
  paridad con el `503` de HTTP; la señal de error es el código de salida). Depende de T011

**Checkpoint**: US1 y US2 verificables de forma independiente (contrato completo del chequeo: señal
positiva y negativa)

---

## Phase 5: User Story 3 - Selección transparente del motor de persistencia (Priority: P2)

**Goal**: `create_repository(database_url)` selecciona PostgreSQL (`postgresql://`/`postgres://`) o
SQLite (`sqlite://`, default `sqlite:///:memory:`); esquema desconocido → fallo explícito; ambos
adaptadores cumplen `IncidentRepositoryPort` sin servidor

**Independent Test**: Llamar `create_repository` con cada esquema y verificar el tipo del adaptador
activo; instanciar `PostgresIncidentRepository` sin servidor (conexión diferida) y verificar
`isinstance(repo, IncidentRepositoryPort)` para ambos adaptadores (quickstart.md §3)

### Tests for User Story 3

> **NOTE**: Write these tests FIRST, ensure they FAIL before implementation

- [x] T016 [US3] `test_bdd_seleccion_de_motor_por_database_url` en
  `tests/test_spec_004_runtime_health.py`: `postgresql://...` y `postgres://...` → instancia de
  `PostgresIncidentRepository`; `sqlite:///:memory:` y variable ausente →
  `SQLiteIncidentRepository`; esquema desconocido (p. ej. `mysql://...`) → `ValueError` con la URL
  incluida en el mensaje (spec US3-esc1/2/3; FR-003/FR-004)
- [x] T017 [US3] `test_repositories_cumplen_puerto_sin_servidor` en
  `tests/test_spec_004_runtime_health.py`: `isinstance` contra `IncidentRepositoryPort` (`Protocol`
  `runtime_checkable`) para `SQLiteIncidentRepository` y `PostgresIncidentRepository` instanciado
  con una URL PostgreSQL sin servidor levantado (conexión diferida, research D2; RNF-002)

### Implementation for User Story 3

- [x] T018 [US3] Crear `src/adapters/outbound/postgres_repository.py` con
  `PostgresIncidentRepository` (research D1/D2/D3; data-model.md §Persistencia): implementa
  exactamente `IncidentRepositoryPort` con `psycopg` (`dict_row` como `row_factory`, SQL
  parametrizado `%s`); constructor que solo guarda el `conninfo` (conexión diferida; esquema
  `CREATE TABLE IF NOT EXISTS` e índices `CREATE INDEX IF NOT EXISTS` análogos `(component,
  status)` y `(duplicate_group_key, status)` creados en el primer uso); `save_incident` con `INSERT
  ... ON CONFLICT (incident_id) DO UPDATE SET ...`; `get_incident`, `find_open_duplicates` (`ORDER
  BY created_at ASC`), `list_active_incidents` (`LOWER(component) = LOWER(%s)`) semánticamente
  equivalentes al adaptador SQLite; timestamps ISO 8601 en columnas `TEXT`; `check_health()` con
  `SELECT 1` en vivo que captura errores del driver y retorna `False` (nunca lanza). Depende de
  T002, T005 y T006
- [x] T019 [US3] Extender `create_repository` en `src/adapters/outbound/factory.py` (research D4):
  prefijos `postgresql://` o `postgres://` → `PostgresIncidentRepository(conninfo)`; lógica SQLite
  intacta (default `sqlite:///:memory:`); cualquier otro esquema → `ValueError` con mensaje
  identificable que incluye la URL (FR-004). Depende de T018

**Checkpoint**: US1+US2+US3 verificables de forma independiente (chequeo completo + selección de
motor)

---

## Phase 6: User Story 4 - Paridad del chequeo entre web y terminal (Priority: P2)

**Goal**: Ambas interfaces reportan el mismo estado para el mismo almacén: cuerpos JSON idénticos
campo por campo; solo cambian el código HTTP frente al código de salida

**Independent Test**: Inyectar el mismo servicio en `create_app` y `create_cli`, consultar el
chequeo por ambas interfaces con el almacén accesible y luego no-disponible, y comparar las
respuestas campo por campo (patrón de `test_spec_003_lifecycle_sla.py`)

### Tests for User Story 4

- [x] T020 [US4] `test_bdd_paridad_chequeo_web_terminal` en `tests/test_spec_004_runtime_health.py`
  (spec US4-esc1/2; research D9): mismo `health_service` inyectado en ambos adaptadores → `GET
  /health` y CLI `health` producen `{"status": "ok", "database": "connected"}` idénticos; con el
  doble no-disponible → ambos reportan `{"status": "error", "database": "unavailable"}` con `503`
  por HTTP y exit 1 por CLI

**Checkpoint**: Paridad verificada; sin tareas de implementación propias (ambos adaptadores ya
delegan en el mismo `IncidentService.check_health()`); cualquier divergencia detectada se corrige
en el adaptador responsable, nunca duplicando reglas

---

## Phase 7: User Story 5 - Orquestación reproducible en dos contenedores (Priority: P3)

**Goal**: Imagen reproducible (`Dockerfile` sobre `python:3.12-slim` con `uv`, `.dockerignore`
limpio) y orquestación `api`+`db` (`postgres:16-alpine`, volumen persistente, `pg_isready`,
`service_healthy`, healthcheck sobre `/health`), validadas estructuralmente sin daemon

**Independent Test**: `docker compose config` valida la estructura sin daemon; las pruebas
automatizadas leen `Dockerfile`, `.dockerignore` y `docker-compose.yml` y afirman el contenido
clave (quickstart.md §5)

### Tests for User Story 5

> **NOTE**: Write these tests FIRST, ensure they FAIL before implementation (los archivos aún no
existen)

- [x] T021 [US5] Pruebas de verificación estructural en `tests/test_spec_004_runtime_health.py`
  (spec US5-esc1..5; RNF-001/RNF-002): leer `Dockerfile` desde la raíz del repo y afirmar imagen
  base `python:3.12-slim`, uso de `uv` (`uv sync`), `EXPOSE 8000` y arranque de `uvicorn
  src.adapters.inbound.api.app:app`; leer `.dockerignore` y afirmar la exclusión de `.venv`,
  `__pycache__`, `.git` y `*.db`; leer `docker-compose.yml` y afirmar `postgres:16-alpine`,
  healthcheck `pg_isready`, volumen persistente, `depends_on` con condición `service_healthy`,
  `DATABASE_URL` apuntando al servicio `db`, healthcheck sobre `/health` y mapeo del puerto 8000.
  Sin daemon Docker ni PostgreSQL levantado

### Implementation for User Story 5

- [x] T022 [P] [US5] Crear `Dockerfile` en la raíz del repo (research D7): multi-etapa sobre
  `python:3.12-slim` — etapa de build copia el binario `uv` (imagen oficial `ghcr.io/astral-sh/uv`)
  y ejecuta `uv sync --frozen` con `pyproject.toml` y `uv.lock`; etapa final copia `src/` y el
  `.venv`, define `WORKDIR /app`, `EXPOSE 8000` y `CMD` arrancando `uvicorn
  src.adapters.inbound.api.app:app --host 0.0.0.0 --port 8000`. Crear `.dockerignore` en la raíz:
  excluye `.venv`, `__pycache__`, `.git`, `.pytest_cache`, `*.db`, `specs/`, `docs/` y
  `CONTEXT_LOG.md`
- [x] T023 [US5] Crear `docker-compose.yml` en la raíz del repo (research D7; data-model.md
  §Topología): servicio `db` con imagen `postgres:16-alpine`, variables
  `POSTGRES_USER`/`POSTGRES_PASSWORD`/`POSTGRES_DB`, volumen persistente nombrado y healthcheck
  `pg_isready`; servicio `api` con `build` del Dockerfile, `DATABASE_URL:
  postgresql://<usuario>:<clave>@db:5432/<base>` apuntando al servicio `db`, `depends_on` con
  condición `service_healthy`, healthcheck sobre `/health` con un one-liner de `urllib` de la
  stdlib (la imagen slim no incluye `curl` ni `wget`) y mapeo `8000:8000`. Depende de T022 (misma
  topología validada por T021)

**Checkpoint**: Todas las historias completas y verificables de forma independiente

---

## Phase 8: Polish & Cross-Cutting Concerns

**Purpose**: Gobernanza documental y Definition of Done (constitución §3; research D10)

- [x] T024 [P] Actualizar `AGENTS.md`: documentar el runtime dual — esquemas aceptados de
  `DATABASE_URL` (`postgresql://`/`postgres://`/`sqlite://`, default `sqlite:///:memory:`, fallo
  explícito por esquema desconocido), `GET /health` (200/503 con sus cuerpos) y el subcomando
  `health` (exit 0/1), y la orquestación (`docker compose up --build`, healthchecks `pg_isready` y
  `/health`). Exigido por la regla de enmienda del Principio III (constitución, Gobernanza)
- [x] T025 [P] Re-medir tokens con `uv run python -m src.context_audit` y actualizar las tablas de
  `CONTEXT_LOG.md` (cambió `src/`; las tablas son mediciones reales, no estimaciones)
- [x] T026 Ejecutar la validación end-to-end de
  `specs/004-postgres-container-runtime/quickstart.md` (suite, fronteras, CLI, HTTP, `docker
  compose config`; la validación en vivo de contenedores es manual y opcional)
- [x] T027 Cierre DoD: `uv run pytest` en verde (incluye los escenarios BDD de H004), `uv run ruff
  check src/` en verde y `tests/test_architecture.py` en verde (recalibrada); ADR-004 y la
  constitución v1.1.0 siguen siendo ciertos; `pyproject.toml` y `AGENTS.md` actualizados en el
  mismo cambio (regla de enmienda)

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: Sin dependencias — empezar inmediato; T002 es la primera tarea de
  implementación
- **Foundational (Phase 2)**: Depende de Phase 1 — BLOQUEA todas las historias (caso de uso de
  salud, fixtures y puertas de fronteras son base común)
- **User Stories (Phases 3–7)**: Todas dependen de Phase 2; luego en orden de prioridad US1 → US2 →
  US3 → US4 → US5
- **Polish (Phase 8)**: Depende de todas las historias completas

### User Story Dependencies

- **US1 (P1)**: Tras Phase 2, sin dependencias de otras historias — MVP (necesita T003)
- **US2 (P1)**: Depende de US1 (completa la rama negativa de la misma ruta y el mismo subcomando)
- **US3 (P2)**: Tras Phase 2 es independiente de US1/US2 (solo fábrica y adaptador), pero T018
  exige T002/T005/T006 resueltos
- **US4 (P2)**: Depende de US1 y US2 (compara las salidas del chequeo entre interfaces)
- **US5 (P3)**: Independiente de US1–US4 en sus archivos
  (Dockerfile/.dockerignore/docker-compose.yml), pero su healthcheck sobre `/health` solo tiene
  sentido con US1+US2 terminados

### Within Each User Story

- Pruebas PRIMERO (deben fallar antes de la implementación — Principio V)
- Servicio antes que adaptadores; esquemas antes que rutas; rama positiva antes que rama negativa
- Los tests de `tests/test_spec_004_runtime_health.py` comparten archivo: las tareas de pruebas
  (T007/T008, T012/T013, T016/T017, T020, T021) se serializan entre sí, aunque las historias
  avancen en paralelo en sus tareas de implementación

### Parallel Opportunities

- Phase 2: T003, T004, T005 y T006 en paralelo (archivos distintos: `src/application/services.py`,
  `tests/conftest.py`, `tests/test_architecture.py`, `ruff.toml` por capa)
- US1: T009 en paralelo con las demás tareas de la historia; T011 en paralelo con T010 (`cli.py` vs
  `app.py`)
- US2: T015 en paralelo con T014 (`cli.py` vs `app.py`)
- US3: T019 tras T018
- US5: T022 y T023 en archivos distintos, pero T023 declara la dependencia sobre T022 (misma
  topología validada por T021)
- Polish: T024 y T025 en paralelo (documentos distintos)
- Las tareas de pruebas comparten `tests/test_spec_004_runtime_health.py`: se serializan entre sí
  (T007/T008 → T012/T013 → T016/T017 → T020 → T021), aunque puedan avanzar en paralelo con tareas
  de implementación de otras historias

---

## Parallel Example: User Story 1

```bash
# Tras Phase 2 (las pruebas comparten archivo: ejecución serializada):
Task: "T007 [US1] test_bdd_chequeo_salud_ok_sqlite_memory en tests/test_spec_004_runtime_health.py"
Task: "T008 [US1] test_bdd_cli_health_ok en tests/test_spec_004_runtime_health.py"

# Luego, en paralelo (archivos distintos):
Task: "T009 [P] [US1] HealthResponse en src/adapters/inbound/api/schemas.py"
Task: "T010 [US1] GET /health en src/adapters/inbound/api/app.py"
Task: "T011 [P] [US1] Subcomando health en src/adapters/inbound/cli.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1: Setup (línea base + `psycopg[binary]`)
2. Complete Phase 2: Foundational (CRITICAL — bloquea todas las historias)
3. Complete Phase 3: User Story 1 (chequeo de salud real `200`/exit 0)
4. **STOP and VALIDATE**: `uv run pytest` con los tests de US1 en verde; validar con `uv run python
   -m src.adapters.inbound.cli health`
5. Demo si está listo

### Incremental Delivery

1. Setup + Foundational → base lista (caso de uso, fixtures, puertas de fronteras)
2. US1 → MVP (chequeo de salud real en verde)
3. US2 → señal honesta de fallo (503/exit 1)
4. US3 → selección de motor + adaptador PostgreSQL
5. US4 → paridad verificada campo por campo
6. US5 → imagen y orquestación de dos contenedores
7. Polish → DoD completo (AGENTS.md, CONTEXT_LOG.md, quickstart, suite verde)

### Parallel Team Strategy

1. El equipo completa Setup + Foundational junto
2. Tras Phase 2: Developer A → US1 y luego US2; Developer B → US3 (solo necesita Phase 2 + T002)
3. US5 puede avanzar en paralelo (archivos propios de orquestación) y US4 cierra al completarse
   US1/US2

---

## Notes

- [P] tasks = different files, no dependencies
- [Story] label maps task to specific user story for traceability
- Cada historia es completable y verificable de forma independiente; los checkpoints permiten parar
  a validar
- Las pruebas se escriben primero y fallan antes de implementar (constitución, Principio V; skill
  `bdd-acceptance`)
- Commit tras cada tarea o grupo lógico
- Evitar: tareas vagas, conflictos de mismo archivo (los tests comparten
  `tests/test_spec_004_runtime_health.py`), dependencias cruzadas que rompan la independencia
- `psycopg` solo en `src/adapters/outbound/`; `src/domain/` intacto; `src/application/` solo gana
  `check_health()` que delega en el puerto existente; la suite corre sin daemon Docker ni
  PostgreSQL (RNF-002)
