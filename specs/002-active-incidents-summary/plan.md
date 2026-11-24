# Implementation Plan: Resumen de incidentes activos (H002)

**Branch**: `002-active-incidents-summary` | **Date**: 2026-11-23 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/002-active-incidents-summary/spec.md`

## Summary

Exponer el resumen de solo lectura de incidentes activos (`OPEN`, `IN_PROGRESS`,
`ESCALATION_REQUIRED`) con totales (`total_active`, `breached_count`) y detalle de siete campos
por incidente, calculando el SLA exclusivamente con `src/domain/sla_calculator.py`. La
persistencia se extrae del legado a un adaptador outbound SQLite nuevo (Opción A de ADR-001:
predicados parametrizados + índice compuesto `(component, status)`, sin tabla `sla_policies`),
seleccionado por configuración (`DATABASE_URL`) tras un puerto `Protocol` en la aplicación, y se
expone con paridad total por HTTP (`GET /api/v1/incidents/summary`) y CLI (`summary`).

## Technical Context

**Language/Version**: Python ≥ 3.10, gestionado con `uv` (`uv sync` como único mecanismo de
preparación del entorno).

**Primary Dependencies**: Runtime: `fastapi`, `pydantic` (v2), `typer`, `uvicorn`, `tiktoken`
(solo auditoría). Desarrollo: `pytest`, `httpx`, `ruff`. Sin dependencias nuevas en este hito.

**Storage**: SQLite mediante `sqlite3` de la biblioteca estándar, sin ORMs ni cachés externas
(constitución §2). Adaptador activo seleccionado por `DATABASE_URL` (default
`sqlite:///:memory:`); consultas parametrizadas `?` en todo momento.

**Testing**: `pytest` con `TestClient` (FastAPI) y `CliRunner` (Typer); almacenamiento aislado
con `:memory:`/`tmp_path`; convención `test_bdd_*` para los escenarios nuevos; verificación de
fronteras con `tests/test_architecture.py` (`ast`) y `uv run ruff check src/`.

**Target Platform**: Linux (servicio HTTP local con `uvicorn` + CLI en terminal).

**Project Type**: Web-service + CLI multi-interfaz sobre un núcleo de dominio determinista.

**Performance Goals**: Resumen sobre un almacén de 10.000 incidentes en menos de 2 segundos
(SC-004). Referencia ADR-001: línea base del anti-patrón N+1 de 7.176,78 ms por consulta sobre
1.000.000 de registros; la Opción A reduce filas transferidas y elimina el N+1.

**Constraints**: Fronteras hexagonales vinculantes (constitución, Principio II): el dominio solo
usa stdlib; la aplicación solo stdlib + dominio; `sqlite3` vive únicamente en
`src/adapters/outbound/`; los adaptadores inbound nunca importan repositorios concretos (solo vía
`src.adapters.outbound.factory`). `evaluate_sla_status` no cambia de firma. El legado
`src/incident_repository.py` queda intacto.

**Scale/Scope**: 10.000 incidentes en operación (hasta 1.000.000 en el benchmark del legado);
una capacidad nueva de solo lectura, sin escritura de incidentes (H003).

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Gate | Veredicto | Evidencia |
| :--- | :-------- | :-------- |
| I. Dominio determinista único | PASS | `src/domain/` sin cambios; minutos, incumplimiento y escalamiento solo vía `evaluate_sla_status`; sin tabla `sla_policies` en el adaptador nuevo (ninguna réplica de las reglas de SLA). |
| II. Arquitectura hexagonal estricta | PASS | `IncidentRepositoryPort` (`typing.Protocol`) en `src/application/ports.py`; `SQLiteIncidentRepository` en `src/adapters/outbound/sqlite_repository.py`; selección por `DATABASE_URL` en `factory.py`; inbound solo delega en `IncidentService`. |
| III. Gobernanza de herramientas | PASS | Solo `sqlite3` stdlib; sin dependencias nuevas; Ruff ya declarado en `pyproject.toml`. |
| IV. Verificación estática de fronteras | PASS | `[tool.ruff.lint]` con `TID251`/`TID252` + `ruff.toml` jerárquicos por capa; `tests/test_architecture.py` extendido a `src/adapters/outbound/`. |
| V. Pruebas BDD obligatorias | PASS | 4 escenarios canónicos del spec → `test_bdd_*` con `TestClient`/`CliRunner` y almacenamiento `:memory:`. |
| §2 Frontera y persistencia | PASS | Legado congelado (deuda intencional conservada); la optimización de ADR-001 aterriza en el adaptador nuevo; esquemas de transporte (Pydantic/CLI) solo en el adaptador. |
| DoD (§3) | PASS | `pytest`, `ruff check src/`, prueba de arquitectura en verde; `CONTEXT_LOG.md` re-medido; ADR-001 pasa a Aceptado; `AGENTS.md` documenta el comando nuevo. |

Sin violaciones que justificar: la opción del `INNER JOIN sla_policies` (Opción B de ADR-001,
rechazada por duplicar la fuente de verdad de las políticas) fue descartada con el equipo; se
adopta la Opción A.

## Project Structure

### Documentation (this feature)

```text
specs/002-active-incidents-summary/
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
├── application/
│   ├── ports.py                  # NUEVO: IncidentRepositoryPort (Protocol, runtime_checkable)
│   ├── ruff.toml                 # NUEVO: extiende pyproject; TID251 banea fastapi/typer/sqlite3/tiktoken/src.adapters
│   └── services.py               # EXTENDIDO: IncidentService.get_active_incidents_summary
├── adapters/
│   ├── inbound/
│   │   ├── api/
│   │   │   ├── schemas.py         # EXTENDIDO: ActiveIncidentItem, ActiveIncidentsSummaryResponse
│   │   │   └── app.py             # EXTENDIDO: GET /api/v1/incidents/summary
│   │   ├── cli.py                 # EXTENDIDO: subcomando summary
│   │   └── ruff.toml             # NUEVO: TID251 banea sqlite3 y módulos concretos de src.adapters.outbound
│   └── outbound/                  # NUEVO paquete
│       ├── __init__.py
│       ├── sqlite_repository.py   # SQLiteIncidentRepository (Opción A de ADR-001)
│       └── factory.py             # create_repository() desde DATABASE_URL
├── domain/
│   ├── ruff.toml                 # NUEVO: TID251 banea fastapi/typer/sqlite3/tiktoken/src.adapters/src.application
│   └── (sin cambios de código)
tests/
├── conftest.py                   # EXTENDIDO: fixtures de repositorio :memory: y servicio
├── test_spec_002_summary.py      # NUEVO: 4 test_bdd_* + validación + paridad + cumplimiento del puerto
└── test_architecture.py          # EXTENDIDO: reglas de frontera para src/adapters/outbound/
```

`pyproject.toml` gana `[tool.ruff]` (`src = ["src"]`) y `[tool.ruff.lint]`
(`select = ["E4", "E7", "E9", "F", "TID"]`, `ban-relative-imports = "parents"`).

**Structure Decision**: Proyecto único (opción por defecto de la plantilla) sobre la estructura
hexagonal existente; el paquete nuevo `src/adapters/outbound/` materializa el destino de ADR-003
y el resto de los directorios ya existe. El legado del `src/` plano no se toca.

## Complexity Tracking

> **Fill ONLY if Constitution Check has violations that must be justified**

Sin violaciones: no aplica.
