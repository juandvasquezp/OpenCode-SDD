# Implementation Plan: Runtime en contenedores con PostgreSQL y chequeo de salud real (H004)

**Branch**: `004-postgres-container-runtime` | **Date**: 2026-11-24 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/004-postgres-container-runtime/spec.md`

## Summary

Exponer un chequeo de salud de conectividad real (`SELECT 1` contra el motor activo) por HTTP
(`GET /health`: 200 `{"status": "ok", "database": "connected"}` / 503
`{"status": "error", "database": "unavailable"}`) y por CLI (subcomando `health`: misma línea JSON,
exit 0/1), ambos delegando en el nuevo caso de uso `IncidentService.check_health()` y este en el
puerto ya declarado. Añadir el adaptador `PostgresIncidentRepository` (`psycopg[binary]` sin ORM,
`dict_row`, SQL parametrizado `%s`, `INSERT ... ON CONFLICT DO UPDATE`, timestamps ISO 8601 en
`TEXT`, índices análogos a SQLite, conexión diferida) seleccionado por `create_repository` según el
esquema de `DATABASE_URL` (`postgresql://`/`postgres://` → PostgreSQL; `sqlite://` o ausencia →
SQLite `:memory:`; esquema desconocido → fallo explícito). Empaquetar el runtime en contenedores:
`Dockerfile` multi-etapa sobre `python:3.12-slim` con `uv`, `.dockerignore` limpio y
`docker-compose.yml` con la topología `api`+`db` de ADR-004 (`postgres:16-alpine`, volumen
persistente, healthcheck `pg_isready`, `depends_on` con `service_healthy`, healthcheck sobre
`/health`). La suite automatizada sigue corriendo sin daemon Docker ni PostgreSQL: SQLite
`:memory:`, dobles de prueba y verificación estructural de los archivos de orquestación
(`tests/test_spec_004_runtime_health.py`).

## Technical Context

**Language/Version**: Python ≥ 3.10, gestionado con `uv` (`uv sync` como único mecanismo de
preparación del entorno).

**Primary Dependencies**: Runtime: `fastapi`, `pydantic` (v2), `typer`, `uvicorn`, `tiktoken`
(solo auditoría) — **nueva**: `psycopg[binary]` (driver PostgreSQL 3, sin ORM; ADR-004).
Desarrollo:
`pytest`, `httpx`, `ruff`. La orquestación usa Docker Compose (herramienta externa de runtime, no
una dependencia del paquete).

**Storage**: Persistencia dual SQLite/PostgreSQL sin ORM (constitución v1.1.0, Principio III).
SQLite (`sqlite3`, stdlib) para desarrollo local y pruebas; PostgreSQL vía `psycopg[binary]` con
SQL
parametrizado (`%s`, `dict_row`) para el runtime de producción en contenedores. Adaptador activo
seleccionado por `DATABASE_URL` (default `sqlite:///:memory:`). Timestamps ISO 8601 en columnas
`TEXT` en ambos motores (paridad temporal exacta); `INSERT ... ON CONFLICT DO UPDATE` como
equivalente semántico del `INSERT OR REPLACE` de SQLite; índices análogos `(component, status)` y
`(duplicate_group_key, status)`; conexión diferida para instanciar sin servidor.

**Testing**: `pytest` con `TestClient` (FastAPI) y `CliRunner` (Typer); almacenamiento aislado con
`:memory:` y dobles de prueba para el contrato negativo del chequeo; convención `test_bdd_*` para
los escenarios nuevos (`tests/test_spec_004_runtime_health.py`); verificación de fronteras con
`tests/test_architecture.py` (`ast`, recalibrado para `psycopg`) y `uv run ruff check src/`
(configuración jerárquica recalibrada). Verificación estructural de `Dockerfile`/`.dockerignore`/
`docker-compose.yml` leyendo archivos, sin daemon (RNF-002).

**Target Platform**: Linux — desarrollo local sin contenedores (SQLite embebido) y runtime de
producción multi-contenedor (API + PostgreSQL 16) con Docker Compose.

**Project Type**: Web-service + CLI multi-interfaz sobre un núcleo de dominio determinista,
empaquetado en imagen de contenedor.

**Performance Goals**: Chequeo de salud en vivo por consulta (`SELECT 1` trivial, sin caché;
FR-005). Entorno completo (API + base dedicada) operativo con un solo comando de orquestación en
menos de 2 minutos (SC-004). Línea base de ADR-001 (10.000 incidentes) conservada por los índices
análogos.

**Constraints**: Fronteras hexagonales vinculantes (constitución, Principio II; skill
`hexagonal-architecture`): `psycopg` vive exclusivamente en `src/adapters/outbound/`;
`src/application/` y `src/domain/` intactos salvo `IncidentService.check_health()` que delega en el
puerto ya existente (`check_health` está declarado en `ports.py` desde H002); los adaptadores
inbound acceden a la persistencia solo vía `src.adapters.outbound.factory`. Sin ORM ni capas de
abstracción pesadas (ADR-001/ADR-004). La suite debe pasar sin daemon Docker ni PostgreSQL
levantado (RNF-002). Paridad permanente de adaptadores de salida: mismo esquema, consultas
semánticamente equivalentes, misma semántica de errores; solo cambia el marcador (`?`/`%s`) y los
timestamps son ISO 8601 en `TEXT` en ambos motores (RNF-003). El legado del `src/` plano queda
congelado. Prosa en español, identificadores en inglés, líneas < 100 caracteres, sin espacios
finales.

**Scale/Scope**: 10.000 incidentes en operación (línea base de ADR-001). Una capacidad nueva
(chequeo de salud), un motor nuevo (PostgreSQL), un runtime nuevo (dos contenedores). Fuera de
alcance: migraciones versionadas, métricas/observabilidad, autenticación, TLS, réplicas.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Gate | Veredicto | Evidencia |
| :--- | :-------- | :-------- |
| I. Dominio determinista único | PASS | Sin cambios en `src/domain/`: ninguna entidad, vocabulario ni regla se toca; `normalize_timestamps` sigue siendo el único dueño de la convención naive/aware y los timestamps cruzan el puerto como ISO 8601 en `TEXT` (el motor no interpreta la zona). El chequeo de salud no clasifica ni evalúa datos. |
| II. Arquitectura hexagonal estricta | PASS | `psycopg` solo en `src/adapters/outbound/postgres_repository.py`, oculto tras `IncidentRepositoryPort` (ya declara `check_health()`); `IncidentService.check_health()` (aplicación) solo delega en el puerto; HTTP y CLI delegan en el mismo caso de uso y obtienen el repositorio vía `factory`; los esquemas de transporte (`HealthResponse`) viven en el adaptador. Dominio y aplicación no conocen el motor activo. |
| III. Gobernanza de herramientas | PASS | `psycopg[binary]` declarado en `pyproject.toml` con versión mínima, justificado por ADR-004; la constitución v1.1.0 ya habilita la persistencia dual sin ORM (enmienda del Principio III consumida por ADR-004). `uv` gestiona el entorno también en el build de la imagen. La regla de enmienda exige actualizar `pyproject.toml` y `AGENTS.md` en el mismo cambio: ambas tareas están en tasks.md. |
| IV. Verificación estática de fronteras | PASS (con recalibración) | Las dos puertas se recalibran para el driver nuevo sin relajar restricciones: `tests/test_architecture.py` añade `psycopg` al conjunto vetado por el dominio y lo permite exclusivamente en `src/adapters/outbound/` (conjunto explícito de drivers de salida); `ruff.toml` jerárquico banea `psycopg` en dominio, aplicación e inbound y banea `src.adapters.outbound.postgres_repository` en inbound (paridad con el baneo del repositorio SQLite). Ambas puertas siguen en verde. |
| V. Pruebas BDD obligatorias | PASS | Los escenarios canónicos del spec → `test_bdd_*` con `TestClient`/`CliRunner` en `tests/test_spec_004_runtime_health.py`, fixtures en `tests/conftest.py`, SQLite `:memory:` y dobles de prueba; paridad web/terminal comparando cuerpos campo por campo; verificación estructural de la orquestación sin daemon (RNF-002). |
| §2 Frontera y persistencia | PASS | Paridad permanente de adaptadores de salida (mismo esquema, consultas semánticamente equivalentes, misma semántica de errores; marcadores `?`/`%s`; ISO 8601 en `TEXT`). `IncidentService` único punto de validación: `GET /health` y CLI `health` no validan entradas (no reciben ninguna). Legado del `src/` plano congelado; la deuda intencional de `get_active_incidents_summary` no se toca. |
| DoD (§3) | PASS | `pytest`, `ruff check src/` y prueba de arquitectura en verde; `CONTEXT_LOG.md` re-medido (cambia `src/`); `AGENTS.md` documenta el runtime dual; ADR-004 y la constitución v1.1.0 siguen siendo ciertos (el ADR pasa de Propuesto a aplicado por la implementación, sin cambio de decisión). |

Sin violaciones que justificar: la enmienda constitucional que habilita PostgreSQL ya está emitida
(v1.1.0, 2026-11-24) y ADR-004 ya está registrado; la recalibración de las puertas de fronteras
(Principio IV) no relaja ninguna restricción — enseña a los verificadores el driver autorizado.

## Project Structure

### Documentation (this feature)

```text
specs/004-postgres-container-runtime/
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
├── domain/                          # INTACTO (ningún cambio en H004)
├── application/
│   ├── ports.py                     # INTACTO: check_health() ya declarado desde H002
│   └── services.py                  # EXTENDIDO: check_health() delega en el puerto
├── adapters/
│   ├── inbound/
│   │   ├── api/
│   │   │   ├── schemas.py           # EXTENDIDO: HealthResponse (status, database)
│   │   │   └── app.py               # EXTENDIDO: GET /health (200 ok, 503 error)
│   │   ├── cli.py                    # EXTENDIDO: subcomando health (JSON stdout, exit 0/1)
│   │   └── ruff.toml                 # AJUSTADO: banea psycopg y el repositorio PostgreSQL
│   └── outbound/
│       ├── postgres_repository.py    # NUEVO: PostgresIncidentRepository (psycopg, dict_row, %s,
│       │                            #   INSERT ... ON CONFLICT DO UPDATE, ISO 8601 en TEXT, índices
│       │                            #   análogos, check_health SELECT 1, conexión diferida)
│       ├── sqlite_repository.py     # INTACTO: check_health() ya implementado
│       └── factory.py                # EXTENDIDO: postgresql://|postgres:// → PostgreSQL;
│                                    #   sqlite:// default :memory:; esquema desconocido → ValueError
tests/
├── conftest.py                      # EXTENDIDO: fixtures health_* y doble no-disponible
├── test_architecture.py             # AJUSTADO: psycopg vetado en dominio, permitido solo en outbound
└── test_spec_004_runtime_health.py  # NUEVO: escenarios BDD + selección de motor +
                                     #   cumplimiento del Protocol + verificación
                                     #   estructural de la orquestación (sin daemon)
Dockerfile                            # NUEVO: multi-etapa, python:3.12-slim + uv, uvicorn :8000
.dockerignore                         # NUEVO: excluye .venv, __pycache__, .git, *.db, specs/, docs/
docker-compose.yml                    # NUEVO: db (postgres:16-alpine, volumen, pg_isready) +
                                      #   api (build, DATABASE_URL→db, service_healthy, /health)
```

**Structure Decision**: Proyecto único (opción por defecto de la plantilla) sobre la estructura
hexagonal existente; todos los directorios de `src/` ya existen y el cambio es incremental (un
módulo nuevo en outbound, extensiones puntuales en aplicación e inbound). Los archivos de
orquestación (`Dockerfile`, `.dockerignore`, `docker-compose.yml`) viven en la raíz del
repositorio (convención estándar de Docker Compose). El legado del `src/` plano no se toca.

## Complexity Tracking

> **Fill ONLY if Constitution Check has violations that must be justified**

Sin violaciones: no aplica. La única decisión estructural del hito (persistencia dual + topología
multi-contenedor) ya está registrada en ADR-004 y habilitada por la enmienda v1.1.0 de la
constitución.
