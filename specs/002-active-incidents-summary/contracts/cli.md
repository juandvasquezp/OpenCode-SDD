# Contrato CLI: Resumen de incidentes activos (H002)

**Fecha**: 2026-11-23 | **Spec**: [spec.md](spec.md) | **Data model**: [data-model.md](../data-model.md)

Adaptador primario de terminal (Typer). Delega siempre en `IncidentService`; no replica reglas
de negocio ni toca persistencia directamente (obtiene el repositorio vía
`src.adapters.outbound.factory`).

## Subcomando

```bash
uv run python -m src.adapters.inbound.cli summary [--component <valor>] [--reference-time <ISO 8601>]
```

## Opciones (ambas opcionales)

| Opción | Tipo | Default | Reglas |
| :----- | :--- | :------ | :----- |
| `--component` | `str` | ausente (todos los activos) | Coincidencia exacta e insensible a mayúsculas. Si se envía, no puede ser vacío ni solo espacios (validación en el caso de uso → exit 1). |
| `--reference-time` | `str` ISO 8601 | instante actual de la consulta | Marca de referencia explícita para la evaluación de SLA; determinista para un valor dado. |

## Salida exitosa — exit 0

Una única línea JSON en `stdout` con el mismo cuerpo que el endpoint HTTP
([http.md](http.md)):

```json
{"total_active":2,"breached_count":1,"incidents":[{"incident_id":"INC-1001","title":"Caída total del gateway de pagos","component":"payments-gateway","severity":"P0","status":"OPEN","elapsed_minutes":75,"requires_escalation":true},{"incident_id":"INC-1004","title":"Latencia intermitente en el login","component":"auth","severity":"P2","status":"IN_PROGRESS","elapsed_minutes":120,"requires_escalation":false}]}
```

- Mismo orden determinista que HTTP: severidad (P0→P3) y, dentro de cada severidad, del más
  antiguo al más reciente.
- **Estado vacío** (sin activos o sin coincidencias): exit 0 con
  `{"total_active":0,"breached_count":0,"incidents":[]}`. Nunca un error.

## Errores — exit 1

`ValidationError` del caso de uso se traduce a `stderr` con el formato heredado del subcomando
`triage` (spec 001):

```text
error: component: no puede estar vacío
```

`--reference-time` con formato no ISO 8601 produce el mismo esquema de error con el campo
responsable.

## Paridad

Para el mismo almacén, filtro y `--reference-time`, la CLI imprime exactamente los mismos
totales y detalle que `GET /api/v1/incidents/summary` (SC-002); solo cambian serialización,
códigos de salida y formato de error.
