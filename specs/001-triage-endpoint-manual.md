# 001 — Triaje multi-interfaz: endpoint HTTP y CLI

- **Estado**: Propuesto
- **Fecha**: 2026-11-23
- **Hito**: H001 — Triaje multi-interfaz
- **Ámbito**: `src/domain/`, `src/application/`, `src/adapters/inbound/`, `specs/`
- **Fuentes**: `docs/ROADMAP.md` (H001), `docs/constitution.md` §1–§3,
  `docs/adr/003-arquitectura-hexagonal.md`, `data/sample_incidents.json`

## 1. Objetivo

Exponer el motor determinista de triaje como servicio HTTP para el frontend y como comando CLI
para soporte, sin duplicar reglas ni persistir estado. Ambas interfaces invocan el mismo caso de
uso y devuelven exactamente la misma clasificación.

## 2. Alcance

### Incluido

- Caso de uso compartido `IncidentService.triage_incident`.
- Adaptador HTTP `POST /api/v1/incidents/triage`.
- Adaptador CLI `triage --incident-id ... --raw-text ...`.
- Validación de entradas vacías o con solo espacios.
- Pruebas BDD por cada adaptador y prueba de arquitectura.

### Fuera de alcance

- Persistencia, historial, base de datos.
- Detección de duplicados entre peticiones.
- Cálculo de SLA, escalamiento y `reference_time`.
- Autenticación, autorización, multi-tenancy y CORS.
- Batch, streaming, archivos o stdin en la CLI.
- Cambios en las reglas de clasificación o en `data/sample_incidents.json`.

## 3. Caso de uso compartido

```python
IncidentService.triage_incident(incident_id: str, raw_text: str) -> TriageResult
```

Reglas:

1. Es stateless: no abre base de datos, no escribe archivos y no consulta duplicados.
2. Valida `incident_id` y `raw_text` con `.strip()`. Si alguno queda vacío, lanza
   `InvalidTriageInput(field, message)`.
3. `incident_id` admite hasta 64 caracteres; no exige el patrón `INC-`.
4. `raw_text` admite entre 1 y 8,000 caracteres después del `strip()`.
5. Delega la clasificación en el dominio; no replica reglas ni mapas de equipos.
6. No usa reloj, aleatoriedad ni fuentes de tiempo implícitas.

## 4. Contrato HTTP

### 4.1 Endpoint

```http
POST /api/v1/incidents/triage
Content-Type: application/json
```

### 4.2 Request

```json
{
  "incident_id": "INC-1001",
  "raw_text": "URGENTE: El gateway de pagos devuelve HTTP 502..."
}
```

- `incident_id` y `raw_text` son obligatorios.
- Los campos desconocidos se ignoran.
- Si falta un campo, no es string, está vacío, contiene solo espacios o excede el límite,
  responde `422`.

### 4.3 Response 200

Devuelve todos los campos de `TriageResult`:

```json
{
  "incident_id": "INC-1001",
  "severity": "P0",
  "component": "payments-gateway",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "payments-gateway:http-502-outage",
  "rationale": "P0 por caída total del flujo crítico de cobros...",
  "consistency_ratio": 1.0
}
```

- `Content-Type: application/json; charset=utf-8`.
- `Cache-Control: no-store`.
- `rationale` es texto en español y no debe ser parseado por los clientes.
- Un reporte válido siempre devuelve 200, incluso si cae en la regla de respaldo.

### 4.4 Errores

Todos los errores del endpoint usan `application/problem+json` (RFC 9457):

```json
{
  "type": "urn:incidentops:problem:validation-error",
  "title": "Solicitud inválida",
  "status": 422,
  "detail": "raw_text no puede estar vacío",
  "errors": [
    {"field": "raw_text", "message": "no puede estar vacío"}
  ]
}
```

| Situación | Status |
| :--- | ---: |
| JSON malformado | 400 |
| Esquema inválido, campo vacío, solo espacios o fuera de límite | 422 |
| Fallo interno no controlado | 500 |

No existe un 422 de negocio por “reporte no clasificable”: la regla de respaldo siempre coincide.

## 5. Contrato CLI

### 5.1 Invocación

```bash
uv run python -m src.adapters.inbound.cli triage \
  --incident-id INC-1001 \
  --raw-text "URGENTE: El gateway de pagos devuelve HTTP 502..."
```

### 5.2 Salida

- Éxito: JSON en una línea por `stdout`, con los mismos siete campos que el HTTP.
- `--help`: ayuda de Typer y exit 0.
- No hay salida humana, `--json`, `--file` ni lectura por `stdin` en H001.

### 5.3 Códigos de salida

| Situación | Código |
| :--- | ---: |
| Triaje exitoso | 0 |
| `incident_id` o `raw_text` vacío/solo espacios | 1 |
| Flag faltante, comando desconocido o uso incorrecto | 2 |
| Fallo interno no controlado | 1 |

Los errores de validación se escriben en `stderr` con el formato
`error: <campo>: <mensaje>`; no se imprime JSON en `stdout`.

## 6. Escenarios BDD

### Escenario 1 — Caída crítica de pagos por HTTP

- **Dado** un reporte `INC-1001` cuyo `raw_text` describe un HTTP 502 en la pasarela de pagos que
  impide cobrar a todos los comercios.
- **Cuando** se envía `POST /api/v1/incidents/triage` con `incident_id="INC-1001"`.
- **Entonces** responde `200 OK` con `severity="P0"`, `component="payments-gateway"`,
  `recommended_team="Backend-Core"` y
  `duplicate_group_key="payments-gateway:http-502-outage"`.

### Escenario 2 — Cuenta individual bloqueada

- **Dado** un reporte `INC-1002` que menciona “hoy”, “tres veces” y una cuenta bloqueada de un
  único usuario.
- **Cuando** se envía `POST /api/v1/incidents/triage`.
- **Entonces** responde `200 OK` con `severity="P3"`, `component="auth-identity"`,
  `recommended_team="Security-IAM"` y
  `duplicate_group_key="auth-identity:account-lockout"`.
- **Y** no se clasifica como P0 por las palabras de urgencia personal.

> Nota: el borrador anterior decía P2; se corrige a P3 para preservar la salida canónica del motor
> y de `CONTEXT_LOG.md`.

### Escenario 3 — Entradas vacías por HTTP

- **Dado** un request con `raw_text=" "` o con `incident_id=""`.
- **Cuando** se envía `POST /api/v1/incidents/triage`.
- **Entonces** responde `422 Unprocessable Entity` con `application/problem+json` y el campo
  inválido identificado en `errors`.
- **Y** no se ejecuta la clasificación.

### Escenario 4 — Paridad de la CLI

- **Dado** el mismo reporte `INC-1001` del Escenario 1.
- **Cuando** se ejecuta
  `uv run python -m src.adapters.inbound.cli triage --incident-id INC-1001 --raw-text "..."`.
- **Entonces** termina con código `0`, imprime JSON válido en `stdout` y devuelve
  `severity="P0"` y `recommended_team="Backend-Core"`, con los mismos campos que el HTTP.

### Escenario 5 — Entradas vacías por CLI

- **Dado** `--raw-text " "` o `--incident-id ""`.
- **Cuando** se ejecuta el subcomando `triage`.
- **Entonces** termina con código `1`, escribe el error en `stderr` y no imprime JSON en `stdout`.

### Escenario 6 — Contrato completo y operación stateless

- **Dado** un reporte válido.
- **Cuando** se envía dos veces por HTTP o se ejecuta dos veces por CLI.
- **Entonces** ambas respuestas son equivalentes, incluyen los siete campos de `TriageResult`
  (con `consistency_ratio=1.0`) y no se conserva historial ni se detectan duplicados entre
  peticiones.

## 7. Matriz de aceptación

| Escenario | Adaptador | Entrada | Resultado esperado |
| :--- | :--- | :--- | :--- |
| 1 | HTTP | `INC-1001`, 502 en pagos | 200, P0, `payments-gateway`, `Backend-Core` |
| 2 | HTTP | `INC-1002`, cuenta bloqueada | 200, P3, `auth-identity`, `Security-IAM` |
| 3 | HTTP | `raw_text=" "` o `incident_id=""` | 422, `problem+json` |
| 4 | CLI | `INC-1001`, 502 en pagos | exit 0, JSON, P0, `Backend-Core` |
| 5 | CLI | campos vacíos | exit 1, error en `stderr` |
| 6 | HTTP + CLI | reporte válido repetido | respuestas equivalentes, sin persistencia |

## 8. Invariantes y no funcionales

- Determinismo: la misma entrada produce la misma clasificación.
- Sin estado: no hay base de datos, caché ni historial.
- Una sola fuente de verdad: HTTP y CLI delegan en `IncidentService` y en el dominio.
- Sin logueo de `raw_text` ni de datos personales.
- `severity` pertenece a `P0|P1|P2|P3`.
- `component` pertenece al conjunto cerrado:
  `payments-gateway`, `reporting-api`, `frontend-ui`, `infra-certificates`,
  `database-cluster`, `auth-identity`.
- `recommended_team` y `duplicate_group_key` se validan al construir `TriageResult`.
- `consistency_ratio` se expone con su valor por defecto `1.0`.

## 9. Limitaciones conocidas

- `fallback-reporting` no tiene condiciones, por lo que cualquier texto no cubierto por una regla
  anterior termina como `P2` de `reporting-api`. El error de “sin regla” es inalcanzable.
- La coincidencia es por subcadena y sin normalización de acentos: `cayo` no coincide con `cayó`.
- No se interpretan negaciones: “no hay pagos” puede activar la regla de pagos.
- No hay detección de duplicados entre peticiones; la clave solo agrupa del lado del cliente.
- No hay SLA, autenticación ni CORS en H001.

## 10. Pruebas y Definition of Done

- `uv run pytest` en verde.
- Pruebas de aceptación de los seis escenarios por el adaptador correspondiente.
- Regresión de los 10 casos de `data/sample_incidents.json` por servicio, HTTP y CLI.
- Prueba de arquitectura con `ast`: `src/domain/` no importa FastAPI, Typer, `sqlite3` ni
  `src.adapters`; `src/application/` solo depende del dominio y de la stdlib.
- `uv run python -m src.triage_rules` sigue produciendo la salida canónica.
- `AGENTS.md` actualizado con los comandos nuevos.
- `CONTEXT_LOG.md` actualizado si el cambio toca `src/`, `data/` o `docs/adr/`.
- ADR-004 aceptado si se mantiene la validación de `component` (ver §12).

## 11. Estructura prevista

```text
src/
  domain/
    models.py          # TriageResult, vocabularios y validaciones
    triage.py          # reglas, mapa componente→equipo y clasificador
  application/
    incident_service.py
  adapters/
    inbound/
      rest.py          # FastAPI
      cli.py           # Typer
  models.py            # shim de compatibilidad
  triage_rules.py      # shim + auditoría __main__
  sla_calculator.py    # sin cambios en H001
```

## 12. Decisiones y gobernanza

- **INC-1002 se mantiene en P3**, no en P2, para no cambiar el comportamiento observable ni el
  fixture canónico.
- **`consistency_ratio` se incluye** en HTTP y CLI porque el contrato pide todos los campos de
  `TriageResult`.
- **Validación de `component`**: añade un vocabulario cerrado que §1.4 no enumera. Requiere
  ADR-004 o enmienda de la constitución antes de implementarse; sin ese ADR, se mantiene la
  validación actual de equipo y clave y se retira la de componente.
- El contrato HTTP/CLI se documenta aquí; no requiere ADR propio.

## 13. Manual rápido

Servidor:

```bash
uv run uvicorn src.adapters.inbound.rest:app --host 127.0.0.1 --port 8000
```

HTTP:

```bash
curl -s -X POST http://127.0.0.1:8000/api/v1/incidents/triage \
  -H 'Content-Type: application/json' \
  -d '{"incident_id":"INC-1001","raw_text":"El gateway devuelve 502 en todos los pagos."}'
```

CLI:

```bash
uv run python -m src.adapters.inbound.cli triage \
  --incident-id INC-1001 \
  --raw-text "El gateway devuelve 502 en todos los pagos."
```
