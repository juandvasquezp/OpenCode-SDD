# Data Model: Resumen de incidentes activos (H002)

**Fecha**: 2026-11-23 | **Spec**: [spec.md](spec.md) | **Research**: [research.md](research.md)

## Entidades de dominio (sin cambios)

El hito no modifica `src/domain/`. Las entidades existentes que intervienen:

- **`Incident`** (`src/domain/models.py`): `incident_id`, `title`, `component`, `severity`
  (`P0`–`P3`), `status` (`OPEN` | `IN_PROGRESS` | `ESCALATION_REQUIRED` | `RESOLVED`),
  `created_at`, `resolved_at`.
- **`SLAEvaluation`** (`src/domain/models.py`): `elapsed_minutes`, `remaining_minutes`,
  `is_breached`, `requires_escalation`, más los campos de la regla aplicada. La produce
  `evaluate_sla_status(incident, reference_time)`; es la única fuente de minutos,
  incumplimiento y escalamiento.

## Persistencia (adaptador outbound, nuevo)

### Tabla `incidents`

Esquema nuevo de `SQLiteIncidentRepository` (no reutiliza el módulo legado):

| Columna | Tipo SQLite | Reglas de validación |
| :------ | :---------- | :------------------- |
| `incident_id` | `TEXT PRIMARY KEY` | No vacío; hasta 64 caracteres (validación del caso de uso en escritura). |
| `title` | `TEXT NOT NULL` | No vacío. |
| `component` | `TEXT NOT NULL` | Texto libre; sin vocabulario cerrado (H001; añadirlo exige ADR-004). |
| `severity` | `TEXT NOT NULL` | `CHECK` en `P0`, `P1`, `P2`, `P3`. |
| `status` | `TEXT NOT NULL` | `CHECK` en `OPEN`, `IN_PROGRESS`, `ESCALATION_REQUIRED`, `RESOLVED`; mayúsculas (no cambiar casing). |
| `created_at` | `TEXT NOT NULL` | ISO 8601. |
| `resolved_at` | `TEXT NULL` | ISO 8601; solo con `status = RESOLVED`. |
| `duplicate_group_key` | `TEXT NULL` | Clave del vocabulario cerrado `VALID_DUPLICATE_GROUP_KEYS`; base de H003 (`find_open_duplicates`). |

- **Índice compuesto**: `CREATE INDEX idx_incidents_component_status ON incidents (component, status)`
  (Opción A de ADR-001).
- **Sin tabla `sla_policies`**: la evaluación de SLA vive solo en el dominio (Principio I;
  research D1).
- **Consultas**: siempre parametrizadas con `?`. `list_active_incidents` filtra
  `status IN ('OPEN','IN_PROGRESS','ESCALATION_REQUIRED')` y, si hay filtro,
  `LOWER(component) = LOWER(?)`.

### Métodos del repositorio (`SQLiteIncidentRepository`)

| Método | Comportamiento |
| :------ | :------------- |
| `save_incident(incident)` | Inserta o reemplaza por `incident_id`. |
| `get_incident(incident_id)` | Devuelve el `Incident` o `None`. |
| `find_open_duplicates(incident)` | Incidentes abiertos con la misma `duplicate_group_key` (base de H003). |
| `list_active_incidents(component_filter)` | Activos (`OPEN`, `IN_PROGRESS`, `ESCALATION_REQUIRED`), con filtro opcional insensible a mayúsculas. |
| `check_health()` | `SELECT 1`; verifica conectividad operativa (base de H004). |

## DTOs de la respuesta (capa de transporte, viven en el adaptador)

### `ActiveIncidentsSummaryResponse`

| Campo | Tipo | Descripción |
| :---- | :--- | :---------- |
| `total_active` | `int` | Total de incidentes activos coincidentes. |
| `breached_count` | `int` | Cuántos de ellos incumplieron su SLA (`is_breached`). |
| `incidents` | `list[ActiveIncidentItem]` | Detalle; orden determinista: severidad (P0→P3) y, dentro de cada severidad, del más antiguo al más reciente. |

### `ActiveIncidentItem`

| Campo | Tipo | Descripción |
| :---- | :--- | :---------- |
| `incident_id` | `str` | Identificador único del incidente. |
| `title` | `str` | Título. |
| `component` | `str` | Componente. |
| `severity` | `str` | `P0`–`P3`. |
| `status` | `str` | Estado activo (`OPEN`, `IN_PROGRESS`, `ESCALATION_REQUIRED`). |
| `elapsed_minutes` | `int` | Minutos consumidos de SLA según el dominio (reloj para P0/P1; hábiles L–V 08:00–18:00 para P2/P3). |
| `requires_escalation` | `bool` | Umbral preventivo 75 % alcanzado o SLA incumplido. |

## Reglas de derivación (única fuente: dominio)

- `elapsed_minutes`, `is_breached` y `requires_escalation` provienen **solo** de
  `evaluate_sla_status` con la `reference_time` resuelta por la aplicación (research D3).
- `breached_count = sum(is_breached)` sobre el detalle; `total_active = len(incidents)`. Los
  totales siempre se recalculan sobre el subconjunto filtrado (FR-005) y son consistentes con el
  detalle (SC-003).

## Transiciones de estado

Fuera de alcance en H002 (solo lectura, FR-010). El resumen **lee** los estados; el ciclo de vida
completo llega en H003.
