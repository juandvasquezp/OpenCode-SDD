# Data Model: Ciclo de vida, duplicados y auditoría de SLA (H003)

**Fecha**: 2026-11-24 | **Spec**: [spec.md](spec.md) | **Research**: [research.md](research.md)

## Entidades de dominio

### `Incident` (`src/domain/models.py`) — EXTENDIDA

| Campo | Tipo | Reglas de validación |
| :---- | :--- | :------------------- |
| `incident_id` | `str` | Provisto: no vacío tras `strip()`, ≤ 64 caracteres. Omitido: autogenerado `INC-<HEX8>` (D3). Único en el almacén (conflicto 409 si ya existe). |
| `title` | `str` | Obligatorio en la creación: no vacío tras `strip()`, ≤ 256 caracteres (default documentado; el spec exige no vacío). |
| `raw_text` | `str` | Obligatorio en la creación: no vacío tras `strip()`, ≤ 8.000 caracteres (reglas vigentes de spec-001). No se persiste: es insumo del triaje. |
| `component` | `str` | Derivado del triaje; texto libre, sin vocabulario cerrado (H001). |
| `severity` | `SeverityLevel` | Derivado del triaje; `P0`–`P3`. |
| `status` | `IncidentStatus` | En creación: opcional, default `OPEN`, vocabulario cerrado (`OPEN`, `IN_PROGRESS`, `ESCALATION_REQUIRED`, `RESOLVED`), mayúsculas. Sin transiciones en H003 (FR-013). |
| `recommended_team` | `Optional[TeamName]` | **NUEVO**, default `None`. Lo fija la creación desde el triaje; vocabulario `VALID_TEAMS`. |
| `duplicate_group_key` | `Optional[str]` | **NUEVO**, default `None`. Lo fija la creación desde el triaje; vocabulario `VALID_DUPLICATE_GROUP_KEYS`. |
| `created_at` | `datetime` | En creación: opcional ISO 8601; si se omite, instante actual (resuelto por la aplicación). |
| `resolved_at` | `Optional[datetime]` | ISO 8601; solo con `status = RESOLVED`. La creación no acepta este campo: un incidente creado directamente como `RESOLVED` queda sin marca de resolución. |

- Los campos nuevos van al final de la dataclass con default `None`: ningún constructor
  existente (siembras, casos del dominio, legado congelado) cambia (research D1).

### `SLAEvaluation` (`src/domain/models.py`) — sin cambios

La produce `evaluate_sla_status(incident, reference_time)`: `incident_id`, `severity`,
`elapsed_minutes`, `allowed_minutes`, `remaining_minutes`, `is_breached`,
`requires_escalation`. Única fuente de minutos, incumplimiento y escalamiento. La normalización
naive/aware (naive = UTC al mezclar) es interna y no cambia la firma (research D2).

## Persistencia (adaptador outbound)

### Tabla `incidents` — EXTENDIDA

| Columna | Tipo SQLite | Reglas de validación |
| :------ | :---------- | :------------------- |
| `incident_id` | `TEXT PRIMARY KEY` | Único; la guarda de conflicto vive en el caso de uso (D4). |
| `title` | `TEXT NOT NULL` | No vacío. |
| `component` | `TEXT NOT NULL` | Texto libre. |
| `severity` | `TEXT NOT NULL` | `CHECK` en `P0`–`P3`. |
| `status` | `TEXT NOT NULL` | `CHECK` en `OPEN`, `IN_PROGRESS`, `ESCALATION_REQUIRED`, `RESOLVED`; mayúsculas. |
| `created_at` | `TEXT NOT NULL` | ISO 8601. |
| `resolved_at` | `TEXT NULL` | ISO 8601; solo con `RESOLVED`. |
| `duplicate_group_key` | `TEXT NULL` | Vocabulario cerrado del dominio. |
| `recommended_team` | `TEXT NULL` | **NUEVA**; vocabulario `VALID_TEAMS`; migración guardada con `PRAGMA table_info` + `ALTER TABLE` para almacenes de archivo de H002 (research D9). |

- **Índices**: `idx_incidents_component_status (component, status)` (H002) y **nuevo**
  `idx_incidents_dup_key (duplicate_group_key, status)` (respalda `find_open_duplicates`).
- **Sin tabla `sla_policies`**: la evaluación de SLA vive solo en el dominio (Principio I).

### Métodos del repositorio (`SQLiteIncidentRepository`)

| Método | Comportamiento |
| :------ | :------------- |
| `save_incident(incident)` | Inserta o reemplaza por `incident_id`; persiste `recommended_team` y `duplicate_group_key` **desde la entidad** (research D5). |
| `get_incident(incident_id)` | Devuelve el `Incident` completo (con los campos nuevos) o `None`. |
| `find_open_duplicates(duplicate_group_key)` | Abiertos con la misma clave, **`ORDER BY created_at ASC`** (más antiguo primero, D7). |
| `list_active_incidents(component_filter)` | Sin cambios (H002). |
| `check_health()` | Sin cambios (base de H004). |

## DTOs de transporte (viven en el adaptador; entradas con `str` planos, research D10)

### `CreateIncidentRequest` (cuerpo de `POST /api/v1/incidents` / opciones de `create`)

| Campo | Tipo | Default | Reglas |
| :---- | :--- | :------ | :----- |
| `title` | `str` | — | Obligatorio; no vacío ni solo espacios (validación en el caso de uso → 422/exit 1). |
| `raw_text` | `str` | — | Obligatorio; no vacío ni solo espacios; ≤ 8.000 caracteres. |
| `incident_id` | `Optional[str]` | `None` (autogenerado) | Si se envía: no vacío, ≤ 64 caracteres; conflicto si ya existe. |
| `created_at` | `Optional[str]` ISO 8601 | `None` (instante actual) | Formato validado en el caso de uso. |
| `status` | `Optional[str]` | `"OPEN"` | Vocabulario cerrado validado en el caso de uso. |

### `IncidentCreatedResponse` (respuesta `201` de la creación)

| Campo | Tipo | Descripción |
| :---- | :--- | :---------- |
| `incident_id` | `str` | Identificador final (provisto o autogenerado `INC-<HEX8>`). |
| `title` | `str` | Título. |
| `component` | `str` | Derivado del triaje. |
| `severity` | `SeverityLevel` | `P0`–`P3`. |
| `status` | `IncidentStatus` | Estado inicial (`OPEN` por defecto). |
| `recommended_team` | `TeamName` | Equipo recomendado por el triaje. |
| `duplicate_group_key` | `str` | Clave de agrupación del triaje. |
| `rationale` | `str` | Justificación de la clasificación (no vacío). |
| `consistency_ratio` | `float` | Ratio del triaje (default 1.0). |
| `created_at` | `str` ISO 8601 | Marca de creación efectiva. |
| `is_duplicate` | `bool` | `true` si hubo equivalente abierto. |
| `duplicate_of` | `list[str]` | Identificadores de todos los equivalentes abiertos, del más antiguo al más reciente. |

### `SLAEvaluationResponse` (respuesta `200` de la auditoría)

| Campo | Tipo | Descripción |
| :---- | :--- | :---------- |
| `incident_id` | `str` | Identificador auditado. |
| `severity` | `SeverityLevel` | Severidad del incidente. |
| `elapsed_minutes` | `int` | Minutos consumidos según cobertura (reloj P0/P1; hábiles L-V 08:00–18:00 P2/P3). |
| `allowed_minutes` | `int` | Máximo de resolución (60/240/480/1440). |
| `remaining_minutes` | `int` | `allowed − elapsed` (puede ser negativo si está incumplido). |
| `is_breached` | `bool` | Incumplimiento estricto (`elapsed > allowed`). |
| `requires_escalation` | `bool` | Umbral preventivo 75 % o incumplimiento; solo no `RESOLVED`. |

### `IncidentDetailResponse` (respuesta `200` de la consulta del ciclo de vida)

| Campo | Tipo | Descripción |
| :---- | :--- | :---------- |
| `incident_id` | `str` | Identificador. |
| `title` | `str` | Título. |
| `component` | `str` | Componente. |
| `severity` | `SeverityLevel` | Severidad. |
| `status` | `IncidentStatus` | Estado actual (fijado en la creación; sin transiciones en H003). |
| `recommended_team` | `Optional[TeamName]` | Equipo recomendado en la creación. |
| `duplicate_group_key` | `Optional[str]` | Clave de agrupación en la creación. |
| `created_at` | `str` ISO 8601 | Marca de creación. |
| `resolved_at` | `Optional[str]` ISO 8601 | Marca de resolución, si aplica. |

## Reglas de derivación (única fuente: dominio)

- La clasificación (`severity`, `component`, `recommended_team`, `duplicate_group_key`,
  `rationale`, `consistency_ratio`) proviene **solo** de `classify_incident_report` (reglas de
  triaje vigentes); la creación la persiste sin recalcularla jamás.
- `is_duplicate` y `duplicate_of` provienen de `find_open_duplicates` (estados abiertos,
  excluyendo el propio id, ordenados del más antiguo al más reciente).
- Todos los campos de `SLAEvaluationResponse` provienen **solo** de `evaluate_sla_status` con la
  referencia resuelta por la aplicación (None → instante actual; cadena → ISO validado).

## Transiciones de estado

Fuera de alcance en H003 (FR-013): el estado se fija en la creación (opcional, default `OPEN`)
y el ciclo de vida se consulta; no existen comandos de transición. El `IncidentStatus` y su
casing se conservan intactos.
