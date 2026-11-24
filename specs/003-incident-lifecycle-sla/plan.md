# Implementation Plan: Ciclo de vida, duplicados y auditoría de SLA (H003)

**Branch**: `003-incident-lifecycle-sla` | **Date**: 2026-11-24 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/003-incident-lifecycle-sla/spec.md`

## Summary

Registrar incidentes entrantes de forma persistente (`create`: clasifica con las reglas de triaje
vigentes, persiste y responde `201` con la clasificación completa, `is_duplicate` y
`duplicate_of`), avisar si ya existía un equivalente abierto (coincidencia por
`duplicate_group_key` solo en estados abiertos, excluyendo `RESOLVED` y el propio id) y auditar
el SLA de un incidente en cualquier instante de referencia (`sla`: determinista, `404` si no
existe, `422` si la referencia es anterior a la creación), con paridad total por HTTP y CLI. El
dominio gana dos campos opcionales en `Incident` (`recommended_team`, `duplicate_group_key`) y
normalización naive/aware en `sla_calculator.py`; la aplicación gana `create_incident`,
`evaluate_incident_sla` y `get_incident_lifecycle` (FR-010) en `IncidentService`; el adaptador
SQLite gana la columna `recommended_team`, el índice `idx_incidents_dup_key (duplicate_group_key,
status)` y orden determinista en `find_open_duplicates`; los adaptadores primarios exponen
`POST /api/v1/incidents`, `GET /api/v1/incidents/{incident_id}/sla`,
`GET /api/v1/incidents/{incident_id}` y los subcomandos `create`, `sla` y `show`.

## Technical Context

**Language/Version**: Python ≥ 3.10, gestionado con `uv` (`uv sync` como único mecanismo de
preparación del entorno).

**Primary Dependencies**: Runtime: `fastapi`, `pydantic` (v2), `typer`, `uvicorn`, `tiktoken`
(solo auditoría). Desarrollo: `pytest`, `httpx`, `ruff`. Sin dependencias nuevas: la
autogeneración de identificadores usa `secrets` de la biblioteca estándar.

**Storage**: SQLite mediante `sqlite3` de la biblioteca estándar, sin ORMs (constitución §2).
Adaptador activo seleccionado por `DATABASE_URL` (default `sqlite:///:memory:`); consultas
parametrizadas `?` en todo momento. Esquema extendido con `recommended_team TEXT NULL` y
migración idempotente (`ALTER TABLE` guardado con `PRAGMA table_info`) para almacenes de archivo
existentes; índice nuevo `idx_incidents_dup_key (duplicate_group_key, status)`.

**Testing**: `pytest` con `TestClient` (FastAPI) y `CliRunner` (Typer); almacenamiento aislado
con `:memory:`; convención `test_bdd_*` para los escenarios nuevos
(`tests/test_spec_003_lifecycle_sla.py`); verificación de fronteras con `tests/test_architecture.py`
(`ast`) y `uv run ruff check src/`.

**Target Platform**: Linux (servicio HTTP local con `uvicorn` + CLI en terminal).

**Project Type**: Web-service + CLI multi-interfaz sobre un núcleo de dominio determinista.

**Performance Goals**: Ciclo operativo crear → detectar duplicado → auditar SLA en menos de
1 minuto por interfaz (SC-004). La creación ejecuta una lectura de conflicto, una consulta de
duplicados (resuelta por `idx_incidents_dup_key`) y una inserción; la auditoría es una lectura
por clave primaria más la evaluación determinista del dominio.

**Constraints**: Fronteras hexagonales vinculantes (constitución, Principio II): el dominio solo
usa stdlib; la aplicación solo stdlib + dominio; `sqlite3` vive únicamente en
`src/adapters/outbound/`; los adaptadores inbound nunca importan repositorios concretos (solo vía
`src.adapters.outbound.factory`). `evaluate_sla_status` no cambia de firma (la normalización
naive/aware es interna). `IncidentService` es el único punto de validación: los esquemas de
transporte usan `str` planos en las entradas y no replican reglas. El legado del `src/` plano
queda congelado. `IncidentStatus` en mayúsculas; `component` sin vocabulario cerrado (H001).

**Scale/Scope**: 10.000 incidentes en operación (línea base de ADR-001). Una capacidad de
escritura nueva (crear) y dos de lectura (auditar SLA, consultar ciclo de vida); sin transiciones
de estado (FR-013).

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Gate | Veredicto | Evidencia |
| :--- | :-------- | :-------- |
| I. Dominio determinista único | PASS | `Incident` gana dos campos opcionales con default `None` (entidad existente, sin redefinir vocabularios); la normalización naive/aware en `sla_calculator.py` usa solo `datetime`/`timezone` de la stdlib; `evaluate_sla_status` sigue siendo la única fuente de minutos, incumplimiento y escalamiento y no cambia de firma; sin ML ni fuentes de tiempo implícitas (toda evaluación recibe su referencia). |
| II. Arquitectura hexagonal estricta | PASS | La escritura aterriza en `IncidentService` (aplicación) tras el puerto existente; `SQLiteIncidentRepository` sigue siendo el único toque de `sqlite3`; FastAPI/Typer solo traducen (`ValidationError`→422 problem+json / exit 1; `IncidentNotFoundError`→404; `IncidentAlreadyExistsError`→409) y obtienen el repositorio vía `factory`; los esquemas Pydantic viven en el adaptador. |
| III. Gobernanza de herramientas | PASS | Sin dependencias nuevas (`secrets` es stdlib); SQLite stdlib sin ORMs; FastAPI/Pydantic/Typer/pytest/Ruff ya declarados. |
| IV. Verificación estática de fronteras | PASS | Sin cambios de configuración: `TID251`/`TID252` jerárquicos ya cubren las capas tocadas; `tests/test_architecture.py` sigue en verde porque ningún import nuevo cruza fronteras (aplicación→dominio; inbound→aplicación+dominio; outbound→puerto+dominio+sqlite3). |
| V. Pruebas BDD obligatorias | PASS | Los 5 escenarios canónicos del spec → `test_bdd_*` con `TestClient`/`CliRunner`, fixtures de `tests/conftest.py` y almacenamiento `:memory:`; paridad REST/CLI comparando cuerpo a cuerpo (skill `bdd-acceptance`). |
| §2 Frontera y persistencia | PASS | Legado congelado (`src/incident_repository.py` intacto; los campos opcionales no rompen sus construcciones); `IncidentService` único punto de validación (esquemas de entrada con `str` planos); tabla SLA normativa única en el dominio; sin tabla `sla_policies`. |
| DoD (§3) | PASS | `pytest`, `ruff check src/`, prueba de arquitectura en verde; `CONTEXT_LOG.md` re-medido (cambia `src/`); `AGENTS.md` documenta los endpoints y subcomandos nuevos; sin ADR nuevo (sin motor nuevo ni cambio de principio: ADR-003 ya es vinculante y la migración es incremental). |

Sin violaciones que justificar: la única decisión de alcance destacable es la inclusión de la
consulta del ciclo de vida (`GET /api/v1/incidents/{incident_id}` / CLI `show`), exigida por
FR-010 y US-4 del spec (clarificación Q1-B del 2026-11-24) aunque la lista de capas provista no la
mencionaba; ver research.md (D8).

## Project Structure

### Documentation (this feature)

```text
specs/003-incident-lifecycle-sla/
├── plan.md              # This file (/speckit.plan command output)
├── research.md          # Phase 0 output (/speckit.plan command)
├── data-model.md        # Phase 1 output (/speckit.plan command)
├── quickstart.md        # Phase 1 output (/speckit.plan command)
├── contracts/           # Phase 1 output (/speckit.plan command)
│   ├── http.md
│   └── cli.md
└── tasks.md             # Phase 2 output (/speckit.tasks command - NOT created by /speckit.plan)
```

### Source Code (repository root)

```text
src/
├── domain/
│   ├── models.py                   # EXTENDIDO: Incident.recommended_team (Optional[TeamName]),
│   │                               #   Incident.duplicate_group_key (Optional[str]), defaults None
│   └── sla_calculator.py           # EXTENDIDO: normalización naive/aware (naive = UTC al mezclar)
│                                   #   como helper público reutilizable; firma de evaluate_sla_status intacta
├── application/
│   ├── ports.py                   # AJUSTADO: save_incident(incident) persiste los campos de la entidad
│   │                               #   (el parámetro duplicate_group_key desaparece: la entidad es la fuente)
│   └── services.py                 # EXTENDIDO: create_incident, evaluate_incident_sla,
│                                   #   get_incident_lifecycle; IncidentNotFoundError,
│                                   #   IncidentAlreadyExistsError; autogeneración INC-<HEX8>
├── adapters/
│   ├── inbound/
│   │   ├── api/
│   │   │   ├── schemas.py          # EXTENDIDO: CreateIncidentRequest, IncidentCreatedResponse,
│   │   │   │                       #   SLAEvaluationResponse, IncidentDetailResponse
│   │   │   └── app.py              # EXTENDIDO: POST /api/v1/incidents (201),
│   │   │                           #   GET /api/v1/incidents/{incident_id}/sla,
│   │   │                           #   GET /api/v1/incidents/{incident_id};
│   │   │                           #   404/409 application/problem+json
│   │   └── cli.py                  # EXTENDIDO: subcomandos create, sla, show
│   └── outbound/
│       └── sqlite_repository.py    # EXTENDIDO: columna recommended_team (+ migración guardada),
│                                   #   índice idx_incidents_dup_key (duplicate_group_key, status),
│                                   #   find_open_duplicates ORDER BY created_at ASC
tests/
├── conftest.py                     # EXTENDIDO: fixtures lifecycle_* (servicio, cliente, CLI) y siembra
└── test_spec_003_lifecycle_sla.py  # NUEVO: 5 escenarios BDD canónicos + complementarios + paridad
```

**Structure Decision**: Proyecto único (opción por defecto de la plantilla) sobre la estructura
hexagonal existente; todos los directorios ya existen y el cambio es puramente incremental
(extensión de módulos). El legado del `src/` plano no se toca.

## Complexity Tracking

> **Fill ONLY if Constitution Check has violations that must be justified**

Sin violaciones: no aplica.
