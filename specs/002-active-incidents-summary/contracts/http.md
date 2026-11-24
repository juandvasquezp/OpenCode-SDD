# Contrato HTTP: Resumen de incidentes activos (H002)

**Fecha**: 2026-11-23 | **Spec**: [spec.md](spec.md) | **Data model**: [data-model.md](../data-model.md)

Adaptador primario REST (FastAPI + Pydantic v2). Delega siempre en `IncidentService`; no replica
reglas de negocio ni toca persistencia directamente (obtiene el repositorio vía
`src.adapters.outbound.factory`).

## Endpoint

```http
GET /api/v1/incidents/summary
```

## Parámetros de consulta (ambos opcionales)

| Parámetro | Tipo | Default | Reglas |
| :-------- | :--- | :------ | :----- |
| `component` | `str` | ausente (todos los activos) | Coincidencia exacta e insensible a mayúsculas. Si se envía, no puede ser vacío ni solo espacios (validación en el caso de uso → `422`). |
| `reference_time` | `str` ISO 8601 | instante actual de la consulta | Marca de referencia explícita para la evaluación de SLA; determinista para un valor dado. |

## Respuesta exitosa — `200 OK`

`Content-Type: application/json`

```json
{
  "total_active": 2,
  "breached_count": 1,
  "incidents": [
    {
      "incident_id": "INC-1001",
      "title": "Caída total del gateway de pagos",
      "component": "payments-gateway",
      "severity": "P0",
      "status": "OPEN",
      "elapsed_minutes": 75,
      "requires_escalation": true
    },
    {
      "incident_id": "INC-1004",
      "title": "Latencia intermitente en el login",
      "component": "auth",
      "severity": "P2",
      "status": "IN_PROGRESS",
      "elapsed_minutes": 120,
      "requires_escalation": false
    }
  ]
}
```

- `incidents` se ordena por severidad (P0→P3) y, dentro de cada severidad, del más antiguo al
  más reciente.
- **Estado vacío** (sin activos o sin coincidencias del filtro): `200 OK` con
  `{"total_active": 0, "breached_count": 0, "incidents": []}`. Nunca un error.

## Errores — `application/problem+json`

| Estado | Causa | Cuerpo |
| :----- | :---- | :----- |
| `422` | `component` vacío o de solo espacios; `reference_time` con formato no ISO 8601. | `application/problem+json` con `title`, `status`, `detail` y el campo responsable, igual formato que el endpoint de triaje (spec 001). |

La traducción de `ValidationError` del caso de uso a `422` vive en el adaptador; la validación
misma vive solo en `IncidentService` (FR-009).

## Paridad

Para el mismo almacén, filtro y `reference_time`, este endpoint devuelve exactamente los mismos
totales y detalle que el subcomando CLI `summary` (SC-002); solo cambia la serialización de
errores.
