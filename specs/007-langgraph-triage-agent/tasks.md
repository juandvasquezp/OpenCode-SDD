# Tasks: Triaje agéntico con respaldo determinista (H007)

**Input**: Design documents from `/specs/007-langgraph-triage-agent/`

**Prerequisites**: plan.md (required), spec.md (required for user stories), research.md, data-model.md, contracts/

**Tests**: Obligatorios por constitución (Principio V): cada escenario BDD del spec se implementa como `test_bdd_*` en `tests/test_spec_007_triage_agent.py`, 100% offline con dobles.

**Organization**: Tasks are grouped by user story to enable independent implementation and testing of each story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (e.g. US1, US2, US3)
- Include exact file paths in descriptions

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Verificar la línea base antes de tocar código.

- [x] T001 Verificar línea base verde: `uv run pytest -q` (133 pruebas) y `uv run ruff check src/` sin cambios previos.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Entidad enriquecida, puerto y caso de uso — bloquea todas las historias.

- [x] T002 [P] Extender `TriageResult` en `src/domain/models.py` con `strategy: str = "heuristic"` y `similar_incident_ids: tuple[str, ...] = ()` (defaults aditivos; sin validación nueva en `__post_init__`), según `data-model.md` → `TriageResult.strategy` y `TriageResult.similar_incident_ids`.
- [x] T003 [P] Declarar `TriageClassifierPort` (`classify(incident_id: str, raw_text: str) -> TriageResult`, `Protocol` + `@runtime_checkable`) en `src/application/ports.py`, según `data-model.md` → `TriageClassifierPort.classify`.
- [x] T004 Implementar la inyección en `src/application/services.py`: `IncidentService.__init__` acepta `triage_classifier: Optional[TriageClassifierPort] = None`; helper privado `_classify()` que delega en el clasificador inyectado o en `classify_incident_report` (comportamiento previo intacto); `triage_incident` y `create_incident` usan `_classify()`; el payload de creación agrega `triage_strategy` y `similar_incident_ids` (lista), según `data-model.md` → `IncidentService` (depende de T002, T003).
- [x] T005 Implementar `RuleBasedTriageClassifier` en `src/adapters/outbound/langgraph_triage_agent.py`: envuelve `classify_incident_report` y reporta `strategy="heuristic"` en modo por defecto o `strategy="heuristic_fallback"` en modo respaldo (parámetro de modo), conservando `similar_incident_ids=()` (depende de T002, T003).

**Checkpoint**: Foundation ready — el camino sin clasificador inyectado reproduce el comportamiento previo (`strategy="heuristic"`).

---

## Phase 3: User Story 1 - Clasificar reportes parafraseados (Priority: P1) 🎯 MVP

**Goal**: Un reporte parafraseado se clasifica con criterio de guardia y las entradas vacías se rechazan antes de invocar al agente.

**Independent Test**: Triaje de una caída total de cobros parafraseada con LLM falso válido → P0/payments-gateway/Backend-Core/`langgraph_agent`; entradas vacías → error de validación sin invocar al agente.

### Tests for User Story 1 ⚠️ (write FIRST, must FAIL)

- [x] T006 [P] [US1] En `tests/test_spec_007_triage_agent.py`: `test_bdd_triaje_agentico_de_reporte_parafraseado` (escenario US1-1: reporte sin "502" ni "urgente" clasificado P0/payments-gateway/Backend-Core con `strategy="langgraph_agent"` vía REST y CLI, con LLM falso inyectado) y `test_bdd_rechazo_de_entradas_vacias_antes_del_agente` (escenario US1-2: entradas en blanco rechazadas con 422/exit 1 sin invocar al clasificador doble).

### Implementation for User Story 1

- [x] T007 [US1] Implementar `LangGraphTriageAgent` en `src/adapters/outbound/langgraph_triage_agent.py`: `StateGraph` con nodos `retrieve_similar_incidents`, `reason_triage` y `fallback_rule_based` + aristas condicionales (compilación única en `__init__`); `reason_triage` usa `ChatGoogleGenerativeAI` perezoso (vía `GEMINI_API_KEY`/`GEMINI_MODEL`) con `.with_structured_output(_TriageVerdict)` y prompt en español con criterios P0–P3, componentes y equipos válidos; la traducción a `TriageResult` delega la validación de vocabulario a `__post_init__` (depende de T005).
- [x] T008 [US1] Exponer los campos nuevos en `src/adapters/inbound/api/schemas.py` (`TriageResponse.strategy`, `TriageResponse.similar_incident_ids`, `IncidentCreatedResponse.triage_strategy`, `IncidentCreatedResponse.similar_incident_ids`) y pasarlos en `src/adapters/inbound/api/app.py` y `src/adapters/inbound/cli.py` (subcomandos `triage` y `create`), según `contracts/http.md` y `contracts/cli.md` (depende de T004).

**Checkpoint**: US1 funcional y verificable de forma independiente.

---

## Phase 4: User Story 2 - Clasificar con el historial como referencia (Priority: P1)

**Goal**: La clasificación consulta antecedentes (abiertos y resueltos, máx. 3, umbral 0,45) y los devuelve como referencia.

**Independent Test**: Con doble del almacén semántico sembrado, la clasificación devuelve `similar_incident_ids` coherentes; con almacén vacío/fallido continúa sin abortar.

### Tests for User Story 2 ⚠️

- [x] T009 [P] [US2] En `tests/test_spec_007_triage_agent.py`: `test_bdd_enriquecimiento_con_incidentes_historicos_similares` (escenario US2-1: doble del almacén devuelve coincidencias → `similar_incident_ids` con los IDs consultados, máx. 3) y `test_bdd_busqueda_vacia_o_fallida_no_aborta` (escenario US2-2: sin antecedentes o almacén en error → clasifica igual, lista vacía, aviso por `stderr`).

### Implementation for User Story 2

- [x] T010 [US2] Terminar el nodo `retrieve_similar_incidents` en `src/adapters/outbound/langgraph_triage_agent.py`: llamada a `IncidentSemanticSearchPort.search_similar(raw_text, limit=3, only_open=False, min_similarity=0.45)` con almacén opcional (`None` → sin referencias), captura de fallos como lista vacía + aviso `stderr`, y propagación de `similar_incident_ids` al resultado (se conservan incluso si el modelo falla después), según `data-model.md` → `LangGraphTriageAgent` (depende de T007).

**Checkpoint**: US1 y US2 funcionan de forma independiente.

---

## Phase 5: User Story 3 - Nunca dejar de clasificar (Priority: P1)

**Goal**: Ante falta de credencial, error/timeout del modelo o salida fuera de vocabulario, la clasificación degrada a las reglas con `heuristic_fallback` y resultado válido.

**Independent Test**: Con LLM falso que lanza excepción o devuelve literal inválido, y sin `GEMINI_API_KEY`, la clasificación es la de las reglas con `strategy="heuristic_fallback"`.

### Tests for User Story 3 ⚠️

- [x] T011 [P] [US3] En `tests/test_spec_007_triage_agent.py`: `test_bdd_fallback_ante_fallo_o_ausencia_de_credenciales` (escenario US3-1 y US3-2: sin `GEMINI_API_KEY`, LLM falso que expira/erra, y veredicto fuera de vocabulario → `heuristic_fallback` válido, conservando referencias consultadas) más pruebas unitarias de los caminos del grafo al estilo de `tests/test_langgraph_duplicate_detector.py`.

### Implementation for User Story 3

- [x] T012 [US3] Terminar el nodo `fallback_rule_based` y el enrutador post-modelo en `src/adapters/outbound/langgraph_triage_agent.py`: captura de falta de credencial, error/timeout y `ValueError` de vocabulario como `needs_fallback`; degradación vía `RuleBasedTriageClassifier` en modo respaldo conservando las referencias consultadas; diagnóstico solo por `stderr` (depende de T010).
- [x] T013 [US3] Actualizar `create_incident_service()` en `src/adapters/outbound/factory.py`: con `GEMINI_API_KEY` inyecta `LangGraphTriageAgent` (con el almacén semántico si hay PostgreSQL vectorial, `None` en caso contrario); sin clave, `RuleBasedTriageClassifier` en modo por defecto; la composición del detector de duplicados no cambia; prueba de composición con `monkeypatch` de `GEMINI_API_KEY` (depende de T012).

**Checkpoint**: US1–US3 funcionan de forma independiente; la degradación nunca expone fallos al usuario.

---

## Phase 6: User Story 4 - Paridad total entre canales (Priority: P2)

**Goal**: REST, CLI y MCP exponen estrategia y referencias en triaje directo y registro completo, sobre el mismo `IncidentService`.

**Independent Test**: El mismo reporte produce los mismos campos de estrategia y referencias en los tres canales; las herramientas MCP documentan el comportamiento.

### Tests for User Story 4 ⚠️

- [x] T014 [P] [US4] En `tests/test_spec_007_triage_agent.py`: `test_bdd_paridad_multi_adaptador_rest_cli_mcp` (escenario US4-1: `POST /api/v1/incidents/triage`, CLI `triage` y las herramientas MCP `triage_incident`/`create_incident` exponen `strategy`/`triage_strategy` y `similar_incident_ids` con paridad campo a campo, invocación directa sobre `src/adapters/inbound/mcp_server.py`).

### Implementation for User Story 4

- [x] T015 [US4] Actualizar `src/adapters/inbound/mcp_server.py`: exponer los campos nuevos en `triage_incident` y `create_incident` y reescribir sus docstrings documentando los campos de salida, el rol de la memoria semántica como referencia de contexto y el comportamiento de respaldo determinista ante errores, según `contracts/mcp.md` (depende de T008).

**Checkpoint**: Los cuatro canales exponen la clasificación enriquecida con paridad total.

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: Documentación, medición y verificación final.

- [x] T016 [P] Actualizar `AGENTS.md`: puerto `TriageClassifierPort`, adaptador `langgraph_triage_agent.py`, composición en factory por `GEMINI_API_KEY`, campos nuevos de triaje/creación y docstrings MCP.
- [x] T017 [P] Re-ejecutar `uv run python -m src.context_audit --symbol evaluate_sla_status`, `--symbol classify_incident_report` y `--compare-formats`; actualizar las tablas de tokens de `CONTEXT_LOG.md` y agregar la nota del hito (cambió `src/`).
- [x] T018 Verificación final: `uv run ruff check src/` ("All checks passed!"; cero `langgraph`/`langchain_*`/`mcp` en `src/domain/` y `src/application/`), `uv run pytest -v` (133 previas + nuevas en verde, incluye `tests/test_architecture.py`) y validación de `specs/007-langgraph-triage-agent/quickstart.md`.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: Sin dependencias.
- **Foundational (Phase 2)**: Depende de T001 — **BLOQUEA** todas las historias.
- **US1 (Phase 3)**: Depende de Phase 2. MVP.
- **US2 (Phase 4)**: Depende de T007 (el grafo existe).
- **US3 (Phase 5)**: Depende de T010 (el nodo de recuperación existe).
- **US4 (Phase 6)**: Depende de T008/T015 (los canales exponen los campos).
- **Polish (Phase 7)**: Depende de todas las historias.

### Within Each User Story

- Tests FIRST (fallan antes de la implementación de su historia).
- Dominio → aplicación → outbound → inbound.
- Cada historia completa antes de la siguiente prioridad.

### Parallel Opportunities

- T002 ∥ T003 (archivos distintos); T006 ∥ T009 ∥ T011 ∥ T014 (misma suite, escenarios independientes); T016 ∥ T017.

## Trazabilidad escenario → prueba

| Escenario (spec.md) | Prueba |
| :--- | :--- |
| US1-1 (paráfrasis agéntica) | `test_bdd_triaje_agentico_de_reporte_parafraseado` |
| US1-2 (rechazo de entradas vacías) | `test_bdd_rechazo_de_entradas_vacias_antes_del_agente` |
| US2-1 (enriquecimiento con historial) | `test_bdd_enriquecimiento_con_incidentes_historicos_similares` |
| US2-2 (búsqueda vacía/fallida) | `test_bdd_busqueda_vacia_o_fallida_no_aborta` |
| US3-1/US3-2 (fallback automático) | `test_bdd_fallback_ante_fallo_o_ausencia_de_credenciales` |
| US4-1 (paridad multi-canal) | `test_bdd_paridad_multi_adaptador_rest_cli_mcp` |

## Implementation Strategy

MVP = Phase 1–3 (US1): clasificación agéntica observable con entradas validadas. Entrega
incremental: US2 (referencias) → US3 (degradación + composición) → US4 (paridad MCP) → Polish.

## Notes

- Los dobles de prueba viven en `tests/test_spec_007_triage_agent.py` (almacén semántico en memoria y LLM falso determinista inyectable por el parámetro `llm` del agente).
- Ninguna tarea toca `src/domain/triage_rules.py`: el motor de reglas se conserva íntegro.
- Commit tras cada fase o grupo lógico.
