# Contrato HTTP: Triaje agéntico con respaldo determinista (H007)

**Fecha**: 2026-12-01 | **Spec**: [spec.md](spec.md) | **Data model**: [data-model.md](../data-model.md)

Adaptador primario REST (FastAPI + Pydantic v2). Delega siempre en `IncidentService`; la
clasificación —de reglas o del agente— la decide el clasificador inyectado vía
`src.adapters.outbound.factory`. Cambios **aditivos** sobre los contratos de H001 y H003: solo se
agregan `strategy`/`triage_strategy` y `similar_incident_ids` a las respuestas existentes.

## Endpoints afectados

```http
POST /api/v1/incidents/triage
POST /api/v1/incidents
```

## 1. Triaje directo — `POST /api/v1/incidents/triage`

### Cuerpo (JSON) — sin cambios

| Campo | Tipo | Reglas |
| :---- | :--- | :----- |
| `incident_id` | `str` | Obligatorio; no vacío ni solo espacios; ≤ 64 caracteres. |
| `raw_text` | `str` | Obligatorio; no vacío ni solo espacios; ≤ 8.000 caracteres. |

### Respuesta exitosa — `200 OK`

`Content-Type: application/json`

```json
{
  "incident_id": "INC-3102",
  "severity": "P0",
  "component": "payments-gateway",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "payments-gateway:http-502-outage",
  "rationale": "Caída total del flujo de cobros en checkout; el agente la vincula con la caída histórica del gateway de pagos.",
  "consistency_ratio": 1.0,
  "strategy": "langgraph_agent",
  "similar_incident_ids": ["INC-1001", "INC-1006"]
}
```

- `strategy`: `heuristic` (reglas por defecto, sin credencial), `langgraph_agent` (agente) o
  `heuristic_fallback` (degradación ante fallo del modelo o salida fuera de vocabulario).
- `similar_incident_ids`: identificadores de incidentes similares consultados como referencia
  (abiertos y resueltos), máximo 3, ordenados por similitud; lista vacía sin historial o sin
  almacén semántico. Se conservan aunque la clasificación degradara al respaldo.

### Errores — sin cambios

Entrada inválida → `422` `application/problem+json` (`incident_id`/`raw_text` vacíos o largos),
validada **antes** de invocar al clasificador o al almacenamiento.

## 2. Creación — `POST /api/v1/incidents`

### Cuerpo (JSON) — sin cambios

El de H003 (`title`, `raw_text`, `incident_id` opcional, `created_at` opcional, `status`
opcional).

### Respuesta exitosa — `201 Created`

Payload de H003 **más** dos claves aditivas:

```json
{
  "incident_id": "INC-3102",
  "title": "Cobros caídos en checkout",
  "component": "payments-gateway",
  "severity": "P0",
  "status": "OPEN",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "payments-gateway:http-502-outage",
  "rationale": "...",
  "consistency_ratio": 1.0,
  "created_at": "2026-12-01T09:00:00",
  "is_duplicate": false,
  "duplicate_of": [],
  "triage_strategy": "langgraph_agent",
  "similar_incident_ids": ["INC-1001", "INC-1006"]
}
```

- En creación la estrategia se llama `triage_strategy` (para no colisionar con la estrategia de
  detección de duplicados del mismo payload).
- `similar_incident_ids` con el mismo significado que en triaje directo.

### Errores — sin cambios

`422` validación, `409` conflicto de identificador; el fallo del proveedor de IA nunca es visible:
degrada a `triage_strategy: "heuristic_fallback"` con resultado válido.
