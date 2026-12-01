# Contrato MCP: Triaje agéntico con respaldo determinista (H007)

**Fecha**: 2026-12-01 | **Spec**: [spec.md](spec.md) | **Data model**: [data-model.md](../data-model.md)

Adaptador primario MCP (SDK oficial v2, `stdio`, ADR-005). Delega siempre en `IncidentService`;
`stdout` queda reservado al protocolo JSON-RPC y todo diagnóstico va a `stderr`. Cambios
**aditivos** sobre el contrato de la Práctica Guiada de la Semana 3.

## Herramientas afectadas

`triage_incident` y `create_incident`.

## 1. `triage_incident`

### Entradas — sin cambios

| Parámetro | Tipo | Reglas |
| :-------- | :--- | :----- |
| `incident_id` | `str` | Obligatorio; no vacío; ≤ 64 caracteres. |
| `raw_text` | `str` | Obligatorio; no vacío; ≤ 8.000 caracteres. |

### Salida

Resultado de triaje enriquecido: campos previos **más** `strategy`
(`heuristic` | `langgraph_agent` | `heuristic_fallback`) y `similar_incident_ids` (lista de
identificadores consultados como referencia, máximo 3, abiertos y resueltos).

### Docstring (descubrimiento para el cliente LLM)

Documenta: los campos nuevos de salida, que la clasificación puede provenir de un agente con IA
que consulta incidentes pasados parecidos como referencia de contexto (memoria semántica), y que
ante cualquier fallo del proveedor la clasificación degrada automáticamente al motor
determinista de reglas (`heuristic_fallback`) sin dejar de responder.

## 2. `create_incident`

### Entradas — sin cambios

Las de la Semana 3 (`title`, `raw_text`, `incident_id` opcional, `created_at` opcional, `status`
opcional).

### Salida

Payload de creación de la Semana 3 **más** `triage_strategy` y `similar_incident_ids` (mismo
significado que en `triage_incident`).

### Docstring (descubrimiento para el cliente LLM)

Documenta: los campos nuevos, el rol de la memoria semántica como referencia de contexto para la
clasificación, y el comportamiento de respaldo determinista ante errores del proveedor de IA.

## Errores — sin cambios

Prefijos estables de `ToolError` (`invalid_argument`, `not_found`, `conflict`, `configuration`,
`storage_unavailable`, `internal_error`); entradas vacías → `invalid_argument` **antes** de
invocar al clasificador o al almacenamiento. El fallo del proveedor de IA nunca es un error de
herramienta: degrada a `heuristic_fallback`.
