# Contrato HTTP: Chequeo de salud (H004)

**Fecha**: 2026-11-24 | **Spec**: [spec.md](spec.md) | **Data model**:
[data-model.md](../data-model.md)

Adaptador primario REST (FastAPI + Pydantic v2). Delega siempre en `IncidentService`; no replica
reglas ni toca persistencia directamente (obtiene el repositorio vía
`src.adapters.outbound.factory`). El endpoint es telemetría operativa: vive fuera del prefijo
`/api/v1/` y no recibe entradas de negocio.

## Endpoints

```http
GET /health
```

## 1. Chequeo de salud — `GET /health`

### Parámetros

Ninguno. El chequeo no recibe entradas: un error de validación jamás se reporta como fallo de
salud (FR-002).

### Respuesta exitosa — `200 OK`

`Content-Type: application/json`

```json
{
  "status": "ok",
  "database": "connected"
}
```

- Se responde `ok` **solo** después de ejecutar un `SELECT 1` real contra el motor activo
  (SQLite o PostgreSQL según `DATABASE_URL`); que el proceso haya arrancado no basta (FR-001).
- Sin caché: cada consulta ejecuta la verificación en vivo; una base que cae después del arranque
  produce `503` en la siguiente consulta (FR-005).

### Respuesta de fallo — `503 Service Unavailable`

`Content-Type: application/json`

```json
{
  "status": "error",
  "database": "unavailable"
}
```

- Se responde `error` cuando el adaptador de persistencia reporta no-disponible
  (`check_health()` retorna falso): la conectividad con el motor activo no puede verificarse
  (FR-002). El cuerpo es JSON plano, **no** `application/problem+json`: el fallo de salud no es un
  error de validación ni de recurso.

## Errores

| Estado | Causa | Cuerpo |
| :----- | :---- | :----- |
| `503` | `IncidentService.check_health()` retorna `False` (motor inaccesible). | JSON plano `{"status": "error", "database": "unavailable"}` (arriba). |

`GET /health` no produce `422` ni `404`: no valida entradas ni consulta recursos de negocio. Los
errores de validación de los demás endpoints conservan su contrato vigente
(`application/problem+json`).

## Paridad

Para el mismo almacén, `GET /health` devuelve exactamente el mismo cuerpo que el subcomando CLI
`health` (SC-001/SC-002); solo cambia la señal de fallo: `503` en HTTP frente a código de salida 1
en la terminal ([cli.md](cli.md)).
