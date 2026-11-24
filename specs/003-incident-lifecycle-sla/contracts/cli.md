# Contrato CLI: Ciclo de vida, duplicados y auditoría de SLA (H003)

**Fecha**: 2026-11-24 | **Spec**: [spec.md](spec.md) | **Data model**: [data-model.md](../data-model.md)

Adaptador primario de terminal (Typer). Delega siempre en `IncidentService`; no replica reglas
de negocio ni toca persistencia directamente (obtiene el repositorio vía
`src.adapters.outbound.factory`).

## Subcomandos

```bash
uv run python -m src.adapters.inbound.cli create --title <t> --raw-text <texto> \
    [--incident-id <id>] [--created-at <ISO 8601>] [--status <estado>]
uv run python -m src.adapters.inbound.cli sla --incident-id <id> [--reference-time <ISO 8601>]
uv run python -m src.adapters.inbound.cli show --incident-id <id>
```

## 1. `create`

### Opciones

| Opción | Tipo | Default | Reglas |
| :----- | :--- | :------ | :----- |
| `--title` | `str` | — | Obligatoria; no vacía ni solo espacios. |
| `--raw-text` | `str` | — | Obligatoria; no vacía ni solo espacios; ≤ 8.000 caracteres. |
| `--incident-id` | `str` | ausente (autogenerado) | Opcional; ≤ 64 caracteres; conflicto si ya existe. |
| `--created-at` | `str` ISO 8601 | ausente (instante actual) | Opcional. |
| `--status` | `str` | `OPEN` | Opcional; vocabulario cerrado. |

### Salida exitosa — exit 0

Una única línea JSON en `stdout` con el mismo cuerpo que `POST /api/v1/incidents`
([http.md](http.md)):

```json
{"incident_id":"INC-1001","title":"Caída total del gateway de pagos","component":"payments-gateway","severity":"P0","status":"OPEN","recommended_team":"Backend-Core","duplicate_group_key":"payments_gateway_outage","rationale":"Errores HTTP 502 masivos en el gateway de pagos","consistency_ratio":1.0,"created_at":"2026-11-24T09:00:00","is_duplicate":false,"duplicate_of":[]}
```

## 2. `sla`

### Opciones

| Opción | Tipo | Default | Reglas |
| :----- | :--- | :------ | :----- |
| `--incident-id` | `str` | — | Obligatoria. |
| `--reference-time` | `str` ISO 8601 | instante actual de la consulta | Determinista para un valor dado; puede ser pasada o presente. |

### Salida exitosa — exit 0

Una única línea JSON en `stdout` con el mismo cuerpo que
`GET /api/v1/incidents/{incident_id}/sla`:

```json
{"incident_id":"INC-1001","severity":"P2","elapsed_minutes":120,"allowed_minutes":480,"remaining_minutes":360,"is_breached":false,"requires_escalation":false}
```

## 3. `show`

### Opciones

| Opción | Tipo | Default |
| :----- | :--- | :------ |
| `--incident-id` | `str` | Obligatoria. |

### Salida exitosa — exit 0

Una única línea JSON en `stdout` con el mismo cuerpo que
`GET /api/v1/incidents/{incident_id}`:

```json
{"incident_id":"INC-1001","title":"Caída total del gateway de pagos","component":"payments-gateway","severity":"P0","status":"OPEN","recommended_team":"Backend-Core","duplicate_group_key":"payments_gateway_outage","created_at":"2026-11-24T09:00:00","resolved_at":null}
```

## Errores — exit 1

`ValidationError` del caso de uso se traduce a `stderr` con el formato heredado (spec 001):

```text
error: title: no puede estar vacío
```

Los errores de recurso siguen el mismo esquema con el campo responsable:

```text
error: incident_id: no existe el incidente
error: incident_id: ya existe un incidente con ese identificador
error: reference_time: no puede ser anterior a la creación del incidente
```

## Paridad

Para el mismo almacén y las mismas opciones, la CLI imprime exactamente los mismos cuerpos que
los endpoints HTTP correspondientes (SC-002/SC-003); solo cambian serialización, códigos de
salida y formato de error.
