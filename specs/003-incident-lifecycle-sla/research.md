# Research: Ciclo de vida, duplicados y auditoría de SLA (H003)

**Fecha**: 2026-11-24 | **Spec**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md)

Fase 0 del plan: consolidación de las decisiones de diseño validadas contra la constitución,
ADR-001, ADR-003 y los skills `hexagonal-architecture` y `bdd-acceptance`. Las decisiones
provienen del spec (sesión de clarificación 2026-11-24) y de la dirección técnica provista por
el equipo.

## D1 — Extensión de `Incident` con campos opcionales

- **Decision**: Añadir a `Incident` (`src/domain/models.py`) los campos
  `recommended_team: Optional[TeamName] = None` y `duplicate_group_key: Optional[str] = None`,
  al final de la dataclass (tras `resolved_at`), con defaults. Ningún constructor existente
  cambia: los casos de verificación de `sla_calculator.py`, las siembras de `tests/conftest.py`
  y el legado congelado siguen funcionando sin tocarlos.
- **Rationale**: La entidad pasa a cargar la clasificación que el triaje produjo en el momento
  de la creación, que es exactamente lo que la persistencia debe conservar (equipo recomendado y
  clave de agrupación). Opcionales con default porque el `Incident` también se construye en
  contextos sin clasificación (siembras de prueba, casos del dominio, legado). El vocabulario no
  cambia: `TeamName` y `VALID_DUPLICATE_GROUP_KEYS` ya existen y `TriageResult` ya los valida.
- **Alternatives considered**: Columnas solo en el repositorio sin tocar la entidad — descartada
  porque la lectura (`get_incident`, `find_open_duplicates`) tendría que devolver entidades sin
  la clasificación, y FR-010 exige exponer equipo y clave en la consulta del ciclo de vida;
  campos obligatorios — descartada porque rompería todas las construcciones existentes.

## D2 — Normalización naive/aware en `sla_calculator.py`

- **Decision**: Añadir un helper público en `src/domain/sla_calculator.py`,
  `normalize_timestamps(created_at, reference_time) -> tuple[datetime, datetime]`: si ambas
  marcas son naive o ambas aware, se devuelven tal cual; si exactamente una es aware, la naive
  se interpreta como UTC (se le adjunta `timezone.utc`). `evaluate_sla_status` lo aplica a
  `incident.created_at` y `end_time` al inicio, sin cambiar su firma ni sus reglas; el caso de uso
  `evaluate_incident_sla` lo reutiliza para el pre-chequeo del 422 (D6). Solo stdlib
  (`datetime.timezone`).
- **Rationale**: Hoy, mezclar una marca naive con una aware produce un `TypeError` no controlado
  (500 en HTTP). El spec exige auditorías deterministas con `reference_time` ISO 8601, que puede
  traer offset (`2026-11-09T09:00:00+00:00`) contra un `created_at` resuelto como
  `datetime.now()` naive. Interpretar la naive como UTC es la convención estándar de sistemas
  distribuidos y preserva los instantes reales; el dominio sigue sin consultar el reloj.
- **Alternatives considered**: Quitar `tzinfo` a la marca aware — descartada porque compara
  relojes de pared de zonas distintas y cambia el instante; rechazar mezclas con error explícito
  — descartada porque la dirección del equipo pidió normalización, no rechazo; normalizar solo en
  la aplicación — descartada porque dejaría el límite del dominio frágil para cualquier otro
  caller y el dominio debe ser robusto en su frontera.

## D3 — Autogeneración de `incident_id` (`INC-<HEX8>`)

- **Decision**: La autogeneración vive en la capa de aplicación
  (`IncidentService.create_incident`): `INC-` + `secrets.token_hex(4).upper()` (8 dígitos
  hexadecimales). Tras generar, se verifica unicidad con `repository.get_incident` y se reintenta
  (máximo 5 intentos); agotados los intentos, `ValidationError("incident_id", ...)` explícito.
  Si el identificador viene provisto, se valida con las reglas vigentes (strip, no vacío, ≤ 64
  caracteres).
- **Rationale**: La unicidad exige consultar el almacén, y el almacén solo es alcanzable desde la
  aplicación tras el puerto (Principio II); el dominio no debe conocer identificadores
  autogenerados ni aleatoriedad. `secrets` es stdlib (Principio III: sin dependencias nuevas) y
  criptográficamente seguro; el formato `INC-<HEX8>` es el acordado en la clarificación. El
  identificador provisto conserva las reglas de spec-001.
- **Alternatives considered**: `uuid.uuid4().hex[:8]` — equivalente en formato, descartado a
  favor de `secrets` por ser el mecanismo canónico de tokens aleatorios; generar en el adaptador
  — descartado porque duplicaría la regla en dos adaptadores y rompería la paridad.

## D4 — Semántica de conflicto por identificador existente

- **Decision**: `create_incident` verifica `repository.get_incident(incident_id)` antes de
  persistir; si existe, lanza `IncidentAlreadyExistsError(incident_id)` (nueva excepción de la
  aplicación, junto a `IncidentNotFoundError`). HTTP la traduce a `409 Conflict`
  `application/problem+json` (tipo `urn:incidentops:problem:incident-conflict`); la CLI a exit 1
  con `error: incident_id: ya existe un incidente con ese identificador` en `stderr`. El
  existente jamás se modifica.
- **Rationale**: Clarificación Q2-B del spec (FR-011): crear nunca debe sobrescribir
  silenciosamente. La validación sigue concentrada en el servicio: los adaptadores solo traducen
  el tipo de error, igual que hacen con `ValidationError` (skill `hexagonal-architecture`). El
  `INSERT OR REPLACE` del adaptador queda como mecánica interna de último recurso, siempre
  precedida por la guarda del caso de uso.
- **Alternatives considered**: Re-registro idempotente (reemplazo) — descartado en clarificación
  (pérdida silenciosa de datos); devolver `201` con semántica de upsert — descartada por la misma
  razón; validación 422 en vez de 409 — descartada: el cuerpo es sintácticamente válido, el
  conflicto es de estado del recurso.

## D5 — El puerto `save_incident` persiste los campos de la entidad

- **Decision**: `IncidentRepositoryPort.save_incident` simplifica su firma a
  `save_incident(incident: Incident) -> None`: `SQLiteIncidentRepository` persiste
  `incident.recommended_team` y `incident.duplicate_group_key` desde la entidad. El parámetro
  explícito `duplicate_group_key` desaparece del puerto.
- **Rationale**: Con D1, la entidad es la única fuente de la clasificación a persistir; un
  parámetro paralelo duplicaría la fuente de verdad (Principio I) y crea dos caminos posibles
  para el mismo dato. Verificado en el repo: ningún caller usa el parámetro (`tests/conftest.py`
  y `tests/test_spec_002_summary.py` llaman `save_incident(incident)`), así que el cambio de
  firma no rompe nada.
- **Alternatives considered**: Mantener el parámetro como override — descartado por crear un
  contrato ambiguo (¿qué pasa si el parámetro difiere del campo?); mover la clave a una tabla
  aparte — descartado por añadir una tabla sin necesidad (ADR-001, minimalismo del adaptador).

## D6 — `422` por referencia anterior a la creación

- **Decision**: `evaluate_incident_sla` resuelve la referencia (None → `datetime.now()`; cadena
  ISO → `datetime.fromisoformat` con `ValidationError` de formato, patrón D3 de H002), obtiene el
  incidente (`None` → `IncidentNotFoundError` → 404) y pre-chequea con `normalize_timestamps`
  (D2): si la referencia normalizada es anterior a `created_at`, lanza
  `ValidationError("reference_time", "no puede ser anterior a la creación del incidente")` →
  `422` en HTTP / exit 1 en CLI. El `ValueError` interno de `evaluate_sla_status` se conserva
  como guarda del dominio.
- **Rationale**: Clarificación del spec (FR-008): la referencia anterior a la creación es un error
  de validación, no una evaluación con minutos en cero. La validación vive en el caso de uso
  (FR-012: ninguna interfaz replica reglas); la guarda del dominio queda como red de seguridad
  para callers directos.
- **Alternatives considered**: Dejar que el `ValueError` del dominio burbujee — descartado porque
  el adaptador HTTP lo convertiría en 500 (error interno), no en 422; evaluar con 0 minutos —
  descartado explícitamente en clarificación.

## D7 — Orden determinista de `duplicate_of`

- **Decision**: `find_open_duplicates` añade `ORDER BY created_at ASC` (del más antiguo al más
  reciente); `create_incident` filtra por `incident_id !=` el nuevo identificador (defensa
  frente a re-creaciones), mapea a identificadores y expone `is_duplicate = len(duplicate_of) >
  0`. La exclusión de `RESOLVED` ya vive en la consulta SQL (`status IN` abiertos).
- **Rationale**: Clarificación del spec (FR-003/FR-004): `duplicate_of` lista **todos** los
  equivalentes abiertos en orden determinista que no depende del momento de la consulta. El
  índice nuevo `idx_incidents_dup_key (duplicate_group_key, status)` respalda la consulta.
- **Alternatives considered**: Solo el más antiguo — descartado en clarificación (el contrato es
  `list[str]`); ordenar en la aplicación — descartado porque el almacén puede hacerlo al leer y
  la aplicación no debe re-ordenar lo que el puerto ya entrega ordenado.

## D8 — Consulta del ciclo de vida (FR-010 / US-4)

- **Decision**: Incluir la consulta individual del ciclo de vida: caso de uso
  `get_incident_lifecycle(incident_id)` en `IncidentService` (lee `get_incident`, lanza
  `IncidentNotFoundError` si no existe), ruta `GET /api/v1/incidents/{incident_id}` y subcomando
  CLI `show`, con respuesta de estado, severidad, componente, equipo recomendado, clave de
  agrupación y marcas de tiempo.
- **Rationale**: La lista de capas provista por el equipo solo mencionaba `create` y `sla`, pero
  el spec aprobado exige FR-010/US-4 (clarificación Q1-B del 2026-11-24: consulta dedicada por
  identificador). El plan debe cubrir el spec completo; el costo es mínimo porque
  `get_incident` ya existe en el puerto y el adaptador. Si el equipo prefiere diferirla, debe
  enmendar el spec primero (gobernanza de la constitución).
- **Alternatives considered**: Diferir US-4 a un hito posterior — descartada sin enmienda del
  spec; doblar la consulta dentro de la respuesta de `sla` — descartada en clarificación Q1
  (opción A rechazada en favor de la consulta dedicada).

## D9 — Migración idempotente del esquema SQLite

- **Decision**: El esquema nuevo crea la tabla con `recommended_team TEXT NULL` desde cero; para
  almacenes de archivo existentes (H002, `DATABASE_URL=sqlite:///<ruta>`), `__init__` ejecuta una
  migración guardada: `PRAGMA table_info(incidents)` y, si la columna no existe,
  `ALTER TABLE incidents ADD COLUMN recommended_team TEXT`. El índice
  `idx_incidents_dup_key` se crea con `IF NOT EXISTS`.
- **Rationale**: `CREATE TABLE IF NOT EXISTS` no altera tablas existentes; sin la migración, un
  almacén de archivo de H002 fallaría al primer `save_incident` con la columna nueva. La guarda
  con `PRAGMA` es idempotente, no requiere herramientas externas (Principio III) y mantiene el
  default `:memory:` intacto para las pruebas.
- **Alternatives considered**: Recrear la base de datos — descartada porque rompería almacenes
  de archivo existentes sin aviso; tabla paralela de clasificación — descartada por añadir una
  tabla y un `JOIN` innecesarios (ADR-001).

## D10 — Esquemas de transporte con `str` planos en las entradas

- **Decision**: `CreateIncidentRequest` declara `title: str`, `raw_text: str`,
  `incident_id: Optional[str]`, `created_at: Optional[str]`, `status: Optional[str]` (default
  `"OPEN"`) — sin `Literal` ni validadores Pydantic de negocio. Las respuestas sí usan los tipos
  del dominio (`SeverityLevel`, `IncidentStatus`, `TeamName`). La validación (vacíos, longitud,
  formato ISO, vocabulario de `status`) vive solo en `IncidentService`.
- **Rationale**: `IncidentService` es el único punto de validación (constitución §2, FR-012): si
  Pydantic rechazara un `status` inválido antes del servicio, la regla estaría duplicada en el
  adaptador y el mensaje de error divergiría entre HTTP y CLI. El patrón ya existe: `TriageRequest`
  usa `str` planos desde spec-001.
- **Alternatives considered**: `Literal` de Pydantic en `status` — descartada por replicar el
  vocabulario en el adaptador; `field_validator` con los límites de longitud — descartada por la
  misma razón.

## D11 — Estrategia de pruebas BDD

- **Decision**: `tests/test_spec_003_lifecycle_sla.py` mapea 1:1 los 5 escenarios canónicos del
  spec a funciones `test_bdd_*` (creación `201` sin duplicados; detección de duplicado abierto
  ignorando `RESOLVED`; auditoría determinista P2 viernes→lunes con `120/480/360/false/false`;
  `404` por id inexistente y `422` por referencia anterior a creación — dos funciones, un
  comportamiento cada una; operación equivalente por CLI `create`/`sla` con paridad cuerpo a
  cuerpo contra HTTP), con `TestClient`/`CliRunner`, fixtures `lifecycle_*` nuevas en
  `tests/conftest.py` (servicio con repositorio `:memory:` inyectado en ambos adaptadores) y
  siembra de duplicados. Pruebas complementarias: conflicto `409`/exit 1, consulta `show` +
  `404`, rechazo de `title`/`raw_text` vacíos y `status` inválido, autogeneración `INC-<HEX8>`.
- **Rationale**: Principio V y skill `bdd-acceptance`: escenarios en lenguaje de negocio antes de
  implementar, adaptadores ejercidos con sus herramientas de prueba (nunca HTTP/CLI real),
  almacenamiento aislado y paridad comparando el mismo JSON. La paridad exige inyectar el mismo
  servicio en `create_app` y `create_cli` (patrón de `test_spec_002_summary.py`).
- **Alternatives considered**: Probar el servicio sin adaptadores — insuficiente (la constitución
  exige recorrer los escenarios por cada adaptador primario); un único test combinando `404` y
  `422` — descartado: un escenario, un comportamiento.

## D12 — Gobernanza documental del cambio

- **Decision**: Al implementar: (1) `AGENTS.md` documenta los endpoints
  (`POST /api/v1/incidents`, `GET /api/v1/incidents/{incident_id}/sla`,
  `GET /api/v1/incidents/{incident_id}`) y los subcomandos (`create`, `sla`, `show`);
  (2) `CONTEXT_LOG.md` se re-mide con `uv run python -m src.context_audit` y sus tablas de
  tokens se actualizan (cambia `src/`); (3) sin ADR nuevo ni enmienda a la constitución: no hay
  motor nuevo, ni cambio de principio, ni nuevo vocabulario.
- **Rationale**: Definition of Done de la constitución (§3): ADR y constitución siguen siendo
  ciertos y las tablas de tokens son mediciones reales. La extensión de `Incident` y el ajuste del
  puerto son migración incremental dentro de ADR-003 (ya vinculante), no una decisión
  estructural nueva.
- **Alternatives considered**: ADR para el cambio de firma del puerto — descartado: el puerto es
  de la aplicación, no una decisión estructural registrada; dejar `CONTEXT_LOG.md` sin re-medir —
  vetado por la constitución.
