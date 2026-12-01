# Contrato CLI: Triaje agéntico con respaldo determinista (H007)

**Fecha**: 2026-12-01 | **Spec**: [spec.md](spec.md) | **Data model**: [data-model.md](../data-model.md)

Adaptador primario CLI (Typer). Delega siempre en `IncidentService`; imprime una línea JSON por
operación exitosa y traduce los errores del caso de uso a `stderr` con exit 1. Cambios
**aditivos** sobre H001 y H003.

## Subcomandos afectados

```bash
uv run python -m src.adapters.inbound.cli triage    --incident-id <id> --raw-text <texto>
uv run python -m src.adapters.inbound.cli create     --title <t> --raw-text <texto> [--incident-id <id>] ...
```

## 1. `triage`

### Salida exitosa (stdout, una línea JSON)

```json
{"incident_id":"INC-3102","severity":"P0","component":"payments-gateway","recommended_team":"Backend-Core","duplicate_group_key":"payments-gateway:http-502-outage","rationale":"...","consistency_ratio":1.0,"strategy":"langgraph_agent","similar_incident_ids":["INC-1001","INC-1006"]}
```

- `strategy` y `similar_incident_ids` con el mismo significado que el contrato HTTP
  ([http.md](http.md)); paridad campo a campo con REST para el mismo reporte.

### Errores — sin cambios

`error: incident_id: no puede estar vacío` (o `raw_text`) en `stderr` con exit 1, validado antes
de invocar al clasificador o al almacenamiento.

## 2. `create`

### Salida exitosa (stdout, una línea JSON)

Payload de H003 más las claves aditivas `triage_strategy` y `similar_incident_ids`:

```json
{"incident_id":"INC-3102","title":"Cobros caídos en checkout","component":"payments-gateway","severity":"P0","status":"OPEN","recommended_team":"Backend-Core","duplicate_group_key":"payments-gateway:http-502-outage","rationale":"...","consistency_ratio":1.0,"created_at":"2026-12-01T09:00:00","is_duplicate":false,"duplicate_of":[],"triage_strategy":"langgraph_agent","similar_incident_ids":["INC-1001","INC-1006"]}
```

### Errores — sin cambios

Validación → `error: <campo>: <mensaje>` en `stderr` con exit 1; conflicto de identificador →
exit 1. El fallo del proveedor de IA nunca alcanza la salida: degrada a
`"triage_strategy":"heuristic_fallback"` con clasificación válida.
