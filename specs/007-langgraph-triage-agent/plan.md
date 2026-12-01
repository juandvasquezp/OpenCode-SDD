# Implementation Plan: Triaje agéntico con respaldo determinista (H007)

**Branch**: `007-langgraph-triage-agent` | **Date**: 2026-12-01 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/007-langgraph-triage-agent/spec.md`

## Summary

Sustituir la clasificación literal por un clasificador con IA tras `TriageClassifierPort`
(ADR-008): un agente LangGraph en `src/adapters/outbound/` que consulta el historial de incidentes
similares (búsqueda semántica de ADR-006, abiertos y resueltos, máximo 3, umbral 0,45) como
referencia de contexto y clasifica con salida estructurada validada contra los vocabularios
cerrados del dominio. El motor de reglas del dominio se conserva íntegro como *baseline* y
fallback automático ante falta de `GEMINI_API_KEY`, error/timeout del modelo o salida fuera de
vocabulario. Todos los canales (REST, CLI, MCP) exponen la clasificación enriquecida con
`strategy`/`triage_strategy` y `similar_incident_ids` a través del mismo `IncidentService`.

## Technical Context

**Language/Version**: Python ≥ 3.10 (runtime efectivo 3.12/3.14), gestionado con `uv`.

**Primary Dependencies**: `fastapi`, `typer`, `mcp` (adaptadores primarios); `langgraph`,
`langchain-google-genai`, `pydantic` (solo `src/adapters/outbound/`); `pgvector`/`psycopg`
(almacén semántico y repositorio PostgreSQL).

**Storage**: SQLite (`:memory:` por defecto) / PostgreSQL vía `DATABASE_URL`; índice semántico
pgvector (`incident_embeddings`, ADR-006).

**Testing**: `pytest` con `TestClient` (FastAPI), `CliRunner` (Typer), cliente MCP in-process y
dobles de prueba (almacén semántico en memoria, LLM falso determinista). Suite 100% offline.

**Target Platform**: Linux server (uvicorn) + CLI + stdio MCP.

**Project Type**: web-service (multi-adaptador: REST + CLI + MCP sobre un mismo caso de uso).

**Performance Goals**: Una única invocación del modelo por clasificación, solo tras resolver la
referencia de contexto; respaldo determinista en O(1) ante cualquier fallo.

**Constraints**: Fronteras hexagonales verificadas por Ruff `TID251` por capa y por
`tests/test_architecture.py` (ast); dominio y aplicación sin `langgraph`, `langchain_*`, `mcp`,
`pgvector`, `sqlite3`; suite sin red ni credenciales; compatibilidad hacia atrás con Semana 2 y
Semana 3.

**Scale/Scope**: 10 casos canónicos del fixture + reportes parafraseados; tres adaptadores
primarios; dos implementaciones del puerto de clasificación.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principio (constitución v1.2.0) | Estado | Evidencia |
| :--- | :--- | :--- |
| I. Dominio determinista único | OK | El dominio no cambia sus reglas; el clasificador con IA vive en outbound tras `TriageClassifierPort` con respaldo garantizado (enmienda ADR-008, v1.2.0). `TriageResult` solo gana campos con defaults. |
| II. Arquitectura hexagonal estricta | OK | Puerto nuevo en `src/application/ports.py`; grafo y LLM solo en `src/adapters/outbound/langgraph_triage_agent.py`; inbound accede solo vía `factory`. |
| III. Gobernanza de herramientas | OK | Sin dependencias nuevas: `langgraph`, `langchain-google-genai` y `pydantic` ya están declaradas (ADR-007). |
| IV. Verificación estática de fronteras | OK | `ruff.toml` de inbound ya veta `langgraph_triage_agent` directo; `test_architecture.py` ya permite `langgraph`/`langchain_google_genai` en outbound. |
| V. Pruebas BDD obligatorias | OK | 5 escenarios BDD en `spec.md` mapeados 1:1 a `tests/test_spec_007_triage_agent.py` con dobles offline. |

Sin violaciones: no hay tabla de complejidad.

## Project Structure

### Documentation (this feature)

```text
specs/007-langgraph-triage-agent/
├── plan.md              # This file (/speckit.plan command output)
├── research.md          # Phase 0 output (/speckit.plan command)
├── data-model.md        # Phase 1 output (/speckit.plan command)
├── quickstart.md        # Phase 1 output (/speckit.plan command)
├── contracts/           # Phase 1 output (/speckit.plan command)
│   ├── http.md
│   ├── cli.md
│   └── mcp.md
└── tasks.md             # Phase 2 output (/speckit.tasks command - NOT created by /speckit.plan)
```

### Source Code (repository root)

```text
src/
├── domain/
│   ├── models.py                    # TriageResult + strategy, similar_incident_ids (defaults)
│   └── triage_rules.py              # Sin cambios: baseline y fallback
├── application/
│   ├── ports.py                     # + TriageClassifierPort (Protocol, runtime_checkable)
│   └── services.py                  # + triage_classifier inyectado; triage_incident/create_incident
├── adapters/
│   ├── outbound/
│   │   ├── langgraph_triage_agent.py  # RuleBasedTriageClassifier + LangGraphTriageAgent (ADR-008)
│   │   └── factory.py               # create_incident_service: agente con GEMINI_API_KEY
│   └── inbound/
│       ├── api/schemas.py           # TriageResponse, IncidentCreatedResponse + campos nuevos
│       ├── api/app.py               # Pasa a través de los campos nuevos
│       ├── cli.py                   # triage/create imprimen strategy y referencias
│       └── mcp_server.py            # Docstrings de triage_incident/create_incident actualizados

tests/
├── conftest.py                       # Fixtures compartidas (sin cambios de comportamiento)
└── test_spec_007_triage_agent.py     # 5 escenarios BDD + unitarias del grafo (offline)
```

**Structure Decision**: Estructura hexagonal vigente (ADR-003): un puerto nuevo en aplicación,
una implementación agéntica en outbound y cero cambios de estructura en inbound salvo la
serialización de los campos aditivos. El punto de composición único sigue siendo
`create_incident_service()`.

## Complexity Tracking

> **Fill ONLY if Constitution Check has violations that must be justified**

Sin violaciones: la constitución v1.2.0 (enmienda ADR-008) habilita explícitamente el clasificador
con IA tras `TriageClassifierPort`.
