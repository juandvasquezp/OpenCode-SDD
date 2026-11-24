# Contrato CLI: Chequeo de salud (H004)

**Fecha**: 2026-11-24 | **Spec**: [spec.md](spec.md) | **Data model**:
[data-model.md](../data-model.md)

Adaptador primario de terminal (Typer). Delega siempre en `IncidentService`; no replica reglas ni
toca persistencia directamente (obtiene el repositorio vía `src.adapters.outbound.factory`).

## Subcomandos

```bash
uv run python -m src.adapters.inbound.cli health
```

## 1. `health`

### Opciones

Ninguna. El chequeo no recibe entradas de negocio.

### Salida exitosa — exit 0

Una única línea JSON en `stdout` con el mismo cuerpo que `GET /health` ([http.md](http.md)):

```json
{"status":"ok","database":"connected"}
```

- La línea se imprime **solo** después de ejecutar un `SELECT 1` real contra el motor activo
  (SQLite o PostgreSQL según `DATABASE_URL`) (FR-001). Sin caché entre invocaciones (FR-005).

### Salida de fallo — exit 1

La misma línea JSON con el estado de no-disponible en `stdout` y código de salida 1:

```json
{"status":"error","database":"unavailable"}
```

- El fallo se reporta cuando el adaptador de persistencia reporta no-disponible
  (`check_health()` retorna falso) (FR-002). El cuerpo se conserva para mantener la paridad campo
  por campo con el `503` de HTTP (US4); la señal de error de la terminal es el código de salida,
  igual que en los demás subcomandos.

## Errores — exit 1

| Causa | Salida |
| :---- | :----- |
| `IncidentService.check_health()` retorna `False` (motor inaccesible). | Línea JSON `{"status":"error","database":"unavailable"}` en `stdout` + exit 1. |

`health` no produce mensajes `error: <campo>: <mensaje>`: no hay entradas validables ni recursos
consultados; los errores de validación de los demás subcomandos conservan su contrato vigente.

## Paridad

Para el mismo almacén, `health` imprime exactamente el mismo cuerpo que `GET /health` (SC-001/
SC-002); solo cambia la señal de fallo: código de salida 1 en la terminal frente a `503` en HTTP.
