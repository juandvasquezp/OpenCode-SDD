# Data Model: Runtime en contenedores con PostgreSQL y chequeo de salud real (H004)

**Fecha**: 2026-11-24 | **Spec**: [spec.md](spec.md) | **Research**: [research.md](research.md)

H004 no añade entidades de dominio: el hito es infraestructura de runtime. Este documento fija los
artefactos de datos nuevos (chequeo de salud, configuración de persistencia) y la paridad exacta de
la persistencia entre SQLite y PostgreSQL (RNF-003).

## Entidades de dominio — SIN CAMBIOS

`Incident`, `TriageResult` y `SLAEvaluation` (`src/domain/models.py`) no se modifican. El dominio
no
conoce el motor activo; `normalize_timestamps` (`src/domain/sla_calculator.py`) sigue siendo el
único
dueño de la convención naive/aware, y los timestamps se serializan a ISO 8601 antes de cruzar el
puerto.

## Artefactos nuevos

### Chequeo de salud (caso de uso `IncidentService.check_health`)

| Atributo | Tipo | Reglas de validación |
| :------- | :--- | :------------------- |
| `status` | `str` | `"ok"` cuando `check_health()` del puerto retorna `True`; `"error"` cuando retorna `False`. Sin caché: cada consulta ejecuta la verificación en vivo (FR-005). |
| `database` | `str` | `"connected"` con `status="ok"`; `"unavailable"` con `status="error"`. |

- El caso de uso valida que el repositorio esté inyectado (`RepositoryNotConfiguredError` si falta,
  patrón de los demás métodos) y delega en `IncidentRepositoryPort.check_health()`; no recibe
  entradas de negocio: un error de validación jamás se reporta como fallo de salud (FR-002).
- No valida datos, no clasifica incidentes ni comprueba otros servicios (spec, Key Entities).

### Configuración de persistencia (`DATABASE_URL` → `create_repository`)

| Esquema de URL | Adaptador activo | Reglas |
| :-------------- | :--------------- | :----- |
| `postgresql://...` o `postgres://...` | `PostgresIncidentRepository` | La URL completa viaja como `conninfo` al driver; conexión diferida (research D2). |
| `sqlite:///:memory:` o ausente | `SQLiteIncidentRepository` (`:memory:`) | Default documentado; desarrollo local y pruebas rápidas sin contenedores. |
| `sqlite:///<ruta>` | `SQLiteIncidentRepository` (archivo) | Lógica vigente de H002, intacta. |
| Cualquier otro esquema | — | `ValueError` explícito con la URL incluida en el mensaje; nunca se adivina el motor (FR-004). |

## Persistencia (adaptadores outbound en paridad permanente, RNF-003)

### Tabla `incidents` en PostgreSQL — idéntica a SQLite columna a columna

| Columna | Tipo PostgreSQL | Reglas de validación |
| :------ | :-------------- | :------------------- |
| `incident_id` | `TEXT PRIMARY KEY` | Único; la guarda de conflicto vive en el caso de uso (H003, D4). |
| `title` | `TEXT NOT NULL` | No vacío. |
| `component` | `TEXT NOT NULL` | Texto libre. |
| `severity` | `TEXT NOT NULL` | `CHECK` en `P0`–`P3`. |
| `status` | `TEXT NOT NULL` | `CHECK` en `OPEN`, `IN_PROGRESS`, `ESCALATION_REQUIRED`, `RESOLVED`; mayúsculas. |
| `created_at` | `TEXT NOT NULL` | ISO 8601 serializado por la entidad; el motor no interpreta la zona. |
| `resolved_at` | `TEXT NULL` | ISO 8601; solo con `RESOLVED`. |
| `duplicate_group_key` | `TEXT NULL` | Vocabulario cerrado del dominio. |
| `recommended_team` | `TEXT NULL` | Vocabulario `VALID_TEAMS`. |

- **Índices análogos**: `idx_incidents_component_status (component, status)` e
  `idx_incidents_dup_key (duplicate_group_key, status)`, ambos `CREATE INDEX IF NOT EXISTS`.
- **Sin tabla `sla_policies`** en ningún motor: la evaluación de SLA vive solo en el dominio
  (Principio I).

### Métodos del repositorio (`PostgresIncidentRepository`, marcadores `%s`, filas `dict_row`)

| Método | Comportamiento (paridad con `SQLiteIncidentRepository`) |
| :------ | :------------------------------------------------------ |
| `__init__(conninfo)` | Guarda la cadena; **no conecta** (research D2). El esquema y los índices se crean en el primer uso. |
| `save_incident(incident)` | `INSERT ... ON CONFLICT (incident_id) DO UPDATE SET ...` (equivalente semántico del `INSERT OR REPLACE` de SQLite); persiste los campos desde la entidad. |
| `get_incident(incident_id)` | `SELECT ... WHERE incident_id = %s`; `None` si no existe. |
| `find_open_duplicates(duplicate_group_key)` | Estados abiertos con la clave dada, `ORDER BY created_at ASC`. |
| `list_active_incidents(component_filter)` | Estados activos; filtro insensible a mayúsculas `LOWER(component) = LOWER(%s)`. |
| `check_health()` | `SELECT 1` en vivo por llamada; cualquier error del driver → `False` (nunca lanza). |

## DTOs de transporte (viven en el adaptador)

### `HealthResponse` (respuesta de `GET /health` y CLI `health`)

| Campo | Tipo | Descripción |
| :---- | :--- | :---------- |
| `status` | `str` | `"ok"` / `"error"`. |
| `database` | `str` | `"connected"` / `"unavailable"`. |

- Éxito HTTP: `200 OK` con `{"status": "ok", "database": "connected"}`.
- Fallo HTTP: `503 Service Unavailable` con `{"status": "error", "database": "unavailable"}` —
  JSON plano, no `application/problem+json` (el fallo de salud no es validación ni recurso).
- CLI: la misma línea JSON; exit 0 en éxito, exit 1 en fallo (contracts/cli.md).

## Topología de runtime (`docker-compose.yml`)

| Servicio | Imagen | Elementos normativos |
| :------- | :----- | :-------------------- |
| `db` | `postgres:16-alpine` | Variables `POSTGRES_USER`/`POSTGRES_PASSWORD`/`POSTGRES_DB`; volumen persistente nombrado; healthcheck `pg_isready`. |
| `api` | Build del `Dockerfile` (`python:3.12-slim` + `uv`) | `DATABASE_URL` apuntando a `db`; `depends_on` con condición `service_healthy`; healthcheck sobre `/health`; mapeo del puerto 8000. |

## Reglas de derivación (única fuente: dominio y caso de uso)

- El estado del chequeo proviene **solo** de `IncidentService.check_health()` →
  `IncidentRepositoryPort.check_health()`; ningún adaptador lo calcula por su cuenta (FR-006).
- El motor activo proviene **solo** de `DATABASE_URL` vía `create_repository()` (FR-003).
- La serialización temporal es siempre ISO 8601 en `TEXT`, en ambos motores; ninguna capa delega
  interpretación de zonas horarias al motor (RNF-003).
