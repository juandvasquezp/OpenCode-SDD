# Data Model: Triaje agéntico con respaldo determinista (H007)

**Fecha**: 2026-12-01 · **Spec**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md)

## Entidades afectadas

### TriageResult (dominio, `src/domain/models.py`)

Resultado de toda clasificación. Cambios **aditivos** con valores por defecto: ningún constructor
existente se rompe (compatibilidad Semana 1/2).

| Campo | Tipo | Default | Reglas |
| :--- | :--- | :--- | :--- |
| `incident_id` | `str` | — | Existente. |
| `severity` | `SeverityLevel` | — | Existente; vocabulario cerrado `P0`–`P3`. |
| `component` | `str` | — | Existente. |
| `recommended_team` | `TeamName` | — | Existente; vocabulario cerrado (`__post_init__`). |
| `duplicate_group_key` | `str` | — | Existente; vocabulario cerrado (`__post_init__`). |
| `rationale` | `str` | — | Existente; en español. |
| `consistency_ratio` | `float` | `1.0` | Existente. |
| `strategy` | `str` | `"heuristic"` | **Nuevo**. Literales estables: `heuristic`, `langgraph_agent`, `heuristic_fallback`. Sin validación de vocabulario en el dominio (metadato de diagnóstico, igual que `DuplicateDetectionResult.strategy`). |
| `similar_incident_ids` | `tuple[str, ...]` | `()` | **Nuevo**. Identificadores consultados como referencia; máximo 3; se serializa como lista JSON en los adaptadores. |

Validación: `__post_init__` existente se conserva sin cambios (equipos y claves cerrados); es el
mecanismo de FR-006 — una salida del modelo fuera de vocabulario falla ruidosamente al construir
el `TriageResult` y el agente la captura como degradación.

### TriageClassifierPort (aplicación, `src/application/ports.py`)

Puerto nuevo (`Protocol`, `@runtime_checkable`):

| Método | Firma | Contrato |
| :--- | :--- | :--- |
| `classify` | `(incident_id: str, raw_text: str) -> TriageResult` | Clasifica un reporte y devuelve la clasificación enriquecida. Implementaciones: `RuleBasedTriageClassifier` y `LangGraphTriageAgent` (outbound). El dominio lo satisface estructuralmente sin importarlo. |

### LangGraphTriageAgent (outbound, `src/adapters/outbound/langgraph_triage_agent.py`)

Estado interno del grafo (`TypedDict`, `total=False`): `incident_id`, `raw_text`,
`similar_incidents`, `similar_incident_ids`, `store_error`, `needs_fallback`, y los campos del
veredicto (`severity`, `component`, `recommended_team`, `duplicate_group_key`, `rationale`,
`strategy`).

Esquema interno `_TriageVerdict` (pydantic, no cruza al dominio): `severity`, `component`,
`recommended_team`, `duplicate_group_key`, `rationale`.

Constantes: `MAX_SIMILAR_REFERENCES = 3`, `MIN_SIMILARITY = 0.45`, `LLM_TIMEOUT_SECONDS = 30`,
`DEFAULT_CHAT_MODEL = "gemini-3.5-flash-lite"`; estrategias `STRATEGY_HEURISTIC = "heuristic"`,
`STRATEGY_AGENT = "langgraph_agent"`, `STRATEGY_FALLBACK = "heuristic_fallback"`.

### IncidentService (aplicación)

- `__init__` gana `triage_classifier: Optional[TriageClassifierPort] = None`.
- `triage_incident` y `create_incident` clasifican vía `self._classify()` → clasificador inyectado
  o `classify_incident_report` (comportamiento previo intacto).
- Payload de `create_incident` gana `triage_strategy: str` y `similar_incident_ids: list[str]`
  (aditivos).

## Transiciones de estado del grafo

| Origen | Condición | Destino |
| :--- | :--- | :--- |
| START | — | `retrieve_similar_incidents` |
| `retrieve_similar_incidents` | error del almacén o almacén no configurado | `reason_triage` (sin referencias, aviso `stderr`) |
| `retrieve_similar_incidents` | recuperación exitosa (con o sin resultados) | `reason_triage` |
| `reason_triage` | veredicto válido dentro del vocabulario | END (`langgraph_agent`) |
| `reason_triage` | falta de credencial, error/timeout del modelo o literal fuera de vocabulario | `fallback_rule_based` |
| `fallback_rule_based` | — | END (`heuristic_fallback`, conserva referencias consultadas) |

## Persistencia

Sin cambios de esquema: ni SQLite ni PostgreSQL almacenan la estrategia ni las referencias (son
diagnóstico de la clasificación en el momento, no estado del incidente). El índice semántico
(ADR-006) no cambia.
