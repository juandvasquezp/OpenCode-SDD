# Contrato HTTP: Ciclo de vida, duplicados y auditoría de SLA (H003)

**Fecha**: 2026-11-24 | **Spec**: [spec.md](spec.md) | **Data model**: [data-model.md](../data-model.md)

Adaptador primario REST (FastAPI + Pydantic v2). Delega siempre en `IncidentService`; no replica
reglas de negocio ni toca persistencia directamente (obtiene el repositorio vía
`src.adapters.outbound.factory`). Las entradas usan `str` planos: la validación vive solo en el
caso de uso (research D10).

## Endpoints

```http
POST /api/v1/incidents
GET  /api/v1/incidents/{incident_id}/sla
GET  /api/v1/incidents/{incident_id}
```

## 1. Creación — `POST /api/v1/incidents`

### Cuerpo (JSON)

| Campo | Tipo | Default | Reglas |
| :---- | :--- | :------ | :----- |
| `title` | `str` | — | Obligatorio; no vacío ni solo espacios. |
| `raw_text` | `str` | — | Obligatorio; no vacío ni solo espacios; ≤ 8.000 caracteres. |
| `incident_id` | `str` | ausente (autogenerado) | Opcional; ≤ 64 caracteres; conflicto si ya existe. |
| `created_at` | `str` ISO 8601 | ausente (instante actual) | Opcional. |
| `status` | `str` | `"OPEN"` | Opcional; vocabulario cerrado. |

### Respuesta exitosa — `201 Created`

`Content-Type: application/json`

```json
{
  "incident_id": "INC-1001",
  "title": "Caída total del gateway de pagos",
  "component": "payments-gateway",
  "severity": "P0",
  "status": "OPEN",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "payments_gateway_outage",
  "rationale": "Errores HTTP 502 masivos en el gateway de pagos",
  "consistency_ratio": 1.0,
  "created_at": "2026-11-24T09:00:00",
  "is_duplicate": false,
  "duplicate_of": []
}
```

- Con un equivalente abierto: `"is_duplicate": true` y `duplicate_of` lista los identificadores
  de **todos** los equivalentes abiertos, del más antiguo al más reciente (los `RESOLVED` nunca
  aparecen; el propio identificador recién creado tampoco).

## 2. Auditoría de SLA — `GET /api/v1/incidents/{incident_id}/sla`

### Parámetros

| Parámetro | Tipo | Default | Reglas |
| :-------- | :--- | :------ | :----- |
| `reference_time` (query, opcional) | `str` ISO 8601 | instante actual de la consulta | Determinista para un valor dado; puede ser pasada o presente. |

### Respuesta exitosa — `200 OK`

```json
{
  "incident_id": "INC-1001",
  "severity": "P2",
  "elapsed_minutes": 120,
  "allowed_minutes": 480,
  "remaining_minutes": 360,
  "is_breached": false,
  "requires_escalation": false
}
```

- Escenario canónico: P2 creado `2026-11-06T17:00:00`, auditado con
  `reference_time=2026-11-09T09:00:00` → `120/480/360/false/false` (el fin de semana no consume
  SLA).

## 3. Consulta del ciclo de vida — `GET /api/v1/incidents/{incident_id}`

### Respuesta exitosa — `200 OK`

```json
{
  "incident_id": "INC-1001",
  "title": "Caída total del gateway de pagos",
  "component": "payments-gateway",
  "severity": "P0",
  "status": "OPEN",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "payments_gateway_outage",
  "created_at": "2026-11-24T09:00:00",
  "resolved_at": null
}
```

## Errores — `application/problem+json`

| Estado | Causa | Cuerpo |
| :----- | :---- | :----- |
| `422` | `title` o `raw_text` vacíos/solo espacios; `incident_id` vacío o > 64 caracteres; `created_at` o `reference_time` con formato no ISO 8601; `status` fuera del vocabulario; `reference_time` anterior a `created_at`. | `application/problem+json` con `title`, `status`, `detail` y el campo responsable (tipo `urn:incidentops:problem:validation-error`), igual formato que los endpoints existentes. |
| `404` | Incidente no registrado (auditoría o consulta del ciclo de vida). | Tipo `urn:incidentops:problem:incident-not-found`. |
| `409` | Creación con `incident_id` ya existente; el existente no se modifica. | Tipo `urn:incidentops:problem:incident-conflict`. |

La traducción de `ValidationError`, `IncidentNotFoundError` e `IncidentAlreadyExistsError` vive
en el adaptador; la validación misma vive solo en `IncidentService` (FR-012).

## Paridad

Para el mismo almacén y los mismos parámetros, estos endpoints devuelven exactamente los mismos
cuerpos que los subcomandos CLI `create`, `sla` y `show` (SC-002/SC-003); solo cambia la
serialización de errores (HTTP: problem+json con código de estado; CLI: `stderr` + exit 1).
