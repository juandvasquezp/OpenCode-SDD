# Research: Runtime en contenedores con PostgreSQL y chequeo de salud real (H004)

**Fecha**: 2026-11-24 | **Spec**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md)

Fase 0 del plan: consolidación de las decisiones de diseño validadas contra la constitución
(v1.1.0), ADR-004, ADR-003 y los skills `hexagonal-architecture` y `bdd-acceptance`. Las
decisiones provienen del spec (sesión de clarificación 2026-11-24), de ADR-004 y de la dirección
técnica provista por el equipo. No quedan NEEDS CLARIFICATION abiertos: la constitución ya
incorporó
la enmienda del Principio III que habilita PostgreSQL.

## D1 — Driver `psycopg[binary]` sin ORM, con `dict_row` y marcadores `%s`

- **Decision**: El adaptador PostgreSQL (`src/adapters/outbound/postgres_repository.py`) usa
  `psycopg` 3 con el extra `[binary]` (rueda binaria, sin compilación local), SQL parametrizado con
  marcadores `%s` y `psycopg.rows.dict_row` como `row_factory` para recibir filas como diccionarios
  (paridad estructural con `sqlite3.Row` del adaptador SQLite). Sin ORM ni capa de abstracción
  intermedia: cada método del puerto es SQL explícito, igual que en `sqlite_repository.py`.
- **Rationale**: ADR-004 fija exactamente este driver y estilo; la constitución (Principio III)
  veta los ORMs y exige SQL parametrizado. `dict_row` permite compartir la forma de la fila
  (`row["incident_id"]`, ...) y por tanto el mismo helper de reconstrucción de entidad que el
  adaptador SQLite, reduciendo la paridad a diferencias de marcador (`?` frente a `%s`).
- **Alternatives considered**: SQLAlchemy/Alembic — vetado por la constitución y ADR-001;
  `psycopg2` (v2) — API antigua, sin `dict_row` nativo, proyecto nuevo sin deuda; driver asíncrono
  (`psycopg` async) — los endpoints actuales son síncronos y el hito no pide cambiar el modelo de
  concurrencia.

## D2 — Conexión diferida (lazy) en `PostgresIncidentRepository`

- **Decision**: El constructor de `PostgresIncidentRepository` solo guarda la cadena de conexión
  (`conninfo`); la conexión `psycopg` se establece en el primer uso (método privado `_connect()`
  que
  crea el esquema `CREATE TABLE IF NOT EXISTS` y los índices `CREATE INDEX IF NOT EXISTS` si aún no
  existen). Ningún método del puerto conecta en el `__init__`.
- **Rationale**: La instancia debe poder crearse sin servidor PostgreSQL disponible (pruebas de
  cumplimiento del puerto y de la fábrica sin servicios levantados, RNF-002); además el
  `depends_on: service_healthy` de la orquestación ya garantiza que `db` responde antes de que
  `api`
  arranque, pero el módulo importable no debe exigirlo. La creación del esquema en el primer uso
  replica el patrón del adaptador SQLite (esquema en el arranque del almacén) sin acoplar la
  importación a la red.
- **Alternatives considered**: Conectar en el constructor — rompería la instanciación sin servidor
  (prueba del Protocol) y la importación del módulo en entornos sin red; pool de conexiones —
  innecesario para el hito (sin réplica ni carga), añade estado que la suite no puede probar sin
  servidor.

## D3 — Paridad exacta de esquema y consultas entre SQLite y PostgreSQL

- **Decision**: El esquema PostgreSQL de `incidents` es columna a columna el de SQLite: mismas
  columnas y restricciones (`incident_id TEXT PRIMARY KEY`, `title/component/severity/status/
  created_at TEXT NOT NULL`, `resolved_at/duplicate_group_key/recommended_team TEXT NULL`,
  `CHECK` de severidad y estados en mayúsculas), timestamps ISO 8601 sobre columnas `TEXT`, e
  índices
  análogos `idx_incidents_component_status (component, status)` e `idx_incidents_dup_key
  (duplicate_group_key, status)`. Las consultas son semánticamente equivalentes: mismo
  `WHERE`/`ORDER BY`, filtro insensible a mayúsculas con `LOWER(component) = LOWER(%s)` y
  `find_open_duplicates` con `ORDER BY created_at ASC`. La única diferencia de escritura:
  `save_incident` usa `INSERT ... ON CONFLICT (incident_id) DO UPDATE SET ...` en PostgreSQL
  (equivalente semántico del `INSERT OR REPLACE` de SQLite: upsert por identificador).
- **Rationale**: RNF-003 y la constitución (§2) hacen de la paridad una restricción permanente:
  mismo esquema, mismas consultas semánticas, misma semántica de errores; solo cambia el marcador
  del driver. Almacenar timestamps como ISO 8601 en `TEXT` elimina la conversión de zonas horarias
  del motor y mantiene a `normalize_timestamps` (dominio) como único dueño de la convención
  naive/aware. `ON CONFLICT DO UPDATE` es el upsert declarativo canónico de PostgreSQL y conserva
  la
  guarda de conflicto del caso de uso (`IncidentAlreadyExistsError` se lanza antes, en la
  aplicación).
- **Alternatives considered**: `TIMESTAMPTZ` nativo — descartado por ADR-004: rompe la paridad
  byte a byte y delega interpretación de zonas al motor; dos tablas por motor — duplica el contrato
  sin beneficio; `INSERT` + `UPDATE` manual — más código y una ventana de carrera que el upsert
  declarativo evita.

## D4 — Selección del motor en la fábrica con fallo explícito

- **Decision**: `create_repository(database_url)` en `src/adapters/outbound/factory.py` discrimina
  por prefijo de esquema: `postgresql://` o `postgres://` → `PostgresIncidentRepository(conninfo)`;
  `sqlite://` (o variable ausente) → `SQLiteIncidentRepository` con default `sqlite:///:memory:`
  (lógica actual intacta); cualquier otro esquema → `ValueError` con mensaje identificable que
  incluye la URL ofendida (patrón vigente, extendido al conjunto nuevo).
- **Rationale**: FR-003/FR-004: el motor se selecciona solo por configuración y un esquema
  desconocido falla explícitamente en el arranque — nunca se adivina ni se degrada. Aceptar ambos
  prefijos cubre las convenciones de URL de `psycopg` y de herramientas del ecosistema sin código
  por entorno. El mensaje de error conserva la forma actual (`Esquema de DATABASE_URL no
  soportado: <url>`) para no romper las pruebas existentes.
- **Alternatives considered**: Mapeo por regex de URL — sobreingeniería para dos familias de
  prefijos; aceptar `postgres://` como alias silencioso de `postgresql://` en la URL reescrita —
  innecesario, `psycopg` acepta ambas formas en el `conninfo`.

## D5 — `check_health()` en `IncidentService` delega en el puerto

- **Decision**: `IncidentService.check_health() -> bool` en
  `src/application/services.py` valida que el repositorio esté inyectado
  (`RepositoryNotConfiguredError` si falta, patrón de los demás casos de uso) y delega en
  `self.repository.check_health()`; la aplicación no importa `psycopg` ni `sqlite3` y no conoce el
  motor activo. Los adaptadores outbound traducen fallos de conectividad a `False` (el chequeo
  PostgreSQL captura `psycopg` errors y devuelve `False`; nunca burbujea una excepción del driver
  como respuesta de salud).
- **Rationale**: FR-006 y la constitución (§2): ambos adaptadores primarios delegan en el mismo
  caso de uso compartido; el puerto ya declara `check_health()` desde H002, así que la aplicación
  solo lo orquesta. La captura a `False` en el adaptador mantiene el contrato del puerto como
  booleano puro (FR-002: no-disponible se reporta, no se lanza) y evita que un 500 del framework
  enmascare un 503 operativo.
- **Alternatives considered**: Que HTTP/CLI llamen al puerto directamente — rompería la paridad y
  el Principio II (los adaptadores primarios solo conocen `IncidentService`); `check_health()`
  que lanza excepción — cambia el contrato del puerto ya publicado y obliga a los dos adaptadores
  outbound a reescribirlo.

## D6 — Contrato del chequeo: `GET /health` y CLI `health`

- **Decision**: `HealthResponse` (`status: str`, `database: str`) en
  `src/adapters/inbound/api/schemas.py`; ruta `GET /health` en `app.py` que llama a
  `incident_service.check_health()`: `True` → `200 OK` con
  `{"status": "ok", "database": "connected"}`; `False` → `503 Service Unavailable` con
  `{"status": "error", "database": "unavailable"}` (JSON plano, no `problem+json`: el fallo de
  salud no es un error de validación ni de recurso). Subcomando `health` en `cli.py`: éxito → una
  línea JSON en `stdout` con el mismo cuerpo y exit 0; fallo → la misma línea JSON
  (`{"status": "error", "database": "unavailable"}`) y exit 1.
- **Rationale**: FR-001/FR-002 fijan los cuerpos exactos; FR-005 exige verificación en vivo por
  consulta (sin caché: cada llamada ejecuta el `SELECT 1` del puerto). La CLI imprime el cuerpo
  también en el fallo para preservar la paridad observable (HTTP 503 lleva cuerpo; el análogo de
  la terminal es la misma línea JSON con exit 1) — la señal de error es el código de salida, igual
  que en los demás subcomandos. `GET /health` queda fuera del prefijo `/api/v1/` porque es
  telemetría operativa, no API de negocio.
- **Alternatives considered**: `problem+json` para el 503 — descartado: el spec fija el cuerpo
  plano y un fallo de salud no tiene `field` responsable; CLI que solo escribe a `stderr` en el
  fallo — pierde el cuerpo comparable con HTTP y la paridad campo por campo de US4.

## D7 — Imagen de contenedor y orquestación de dos servicios

- **Decision**: `Dockerfile` multi-etapa sobre `python:3.12-slim`: etapa de build copia el binario
  `uv` (imagen oficial `ghcr.io/astral-sh/uv`) y ejecuta `uv sync --frozen` sobre `pyproject.toml`
  y `uv.lock`; la etapa final copia `src/` y el `.venv` resultante, declara `EXPOSE 8000` y arranca
  `uvicorn src.adapters.inbound.api.app:app --host 0.0.0.0 --port 8000`. `.dockerignore` excluye
  artefactos locales (`.venv`, `__pycache__`, `.git`, `.pytest_cache`, `*.db`, `specs/`, `docs/`,
  `CONTEXT_LOG.md`). `docker-compose.yml` con: servicio `db` (`postgres:16-alpine`, variables
  `POSTGRES_USER`/`POSTGRES_PASSWORD`/`POSTGRES_DB`, volumen persistente nombrado, healthcheck
  `pg_isready -U $POSTGRES_USER -d $POSTGRES_DB`) y servicio `api` (build del Dockerfile,
  `DATABASE_URL: postgresql://<usuario>:<clave>@db:5432/<base>`, `depends_on` con condición
  `service_healthy`, healthcheck sobre `/health` con un one-liner de `urllib` de la stdlib — la
  imagen slim no incluye `curl` ni `wget` — y mapeo `8000:8000`).
- **Rationale**: FR-007/RNF-001: build reproducible desde las dependencias declaradas y resueltas
  por `uv` (único mecanismo de preparación, Principio III); multi-etapa separa las herramientas de
  build del runtime. ADR-004 fija la topología `api`+`db`, `pg_isready` para `db` y el chequeo real
  sobre `/health` para `api`; `service_healthy` hace explícita la espera (US5-esc2). El healthcheck
  con `urllib` evita instalar paquetes extra en la imagen y mantiene la imagen mínima.
- **Alternatives considered**: Imagen directa sin etapas — válida pero mezcla caché de build en el
  runtime; `curl` en el healthcheck — exige `apt-get install` y engorda la imagen; `wget` — no está
  en `python:3.12-slim`; variable `DATABASE_URL` con `postgres://` — aceptado también por la
  fábrica, pero se documenta `postgresql://` como canónico.

## D8 — Verificación de fronteras actualizada para `psycopg`

- **Decision**: Enseñar el driver nuevo a las dos puertas de fronteras, sin relajar ninguna
  restricción existente: (1) `tests/test_architecture.py` — añadir `psycopg` al conjunto
  `FRAMEWORKS` que el dominio veta y permitirlo exclusivamente en
  `test_outbound_solo_stdlib_dominio_y_aplicacion` (conjunto explícito de drivers de salida
  permitidos: `{"psycopg"}` junto a la stdlib); la prueba de la aplicación ya lo rechaza (no es
  stdlib) y la de inbound ya veta todo módulo de `src.adapters.outbound` distinto de `factory`.
  (2) `ruff.toml` jerárquico — añadir `"psycopg"` a `banned-api` de `src/domain/ruff.toml` y
  `src/application/ruff.toml` (mismo mensaje que `sqlite3`), y en `src/adapters/inbound/ruff.toml`
  banear `"psycopg"` y `"src.adapters.outbound.postgres_repository"` (paridad con el baneo del
  repositorio SQLite concreto).
- **Rationale**: RNF-004: `psycopg` vive solo en `src/adapters/outbound/` y la verificación
  estática
  sigue en verde. Sin estos ajustes, la prueba `ast` falla de forma correcta (el test outbound hoy
  solo admite stdlib) — el cambio no relaja la frontera, la recalibra para el motor habilitado por
  ADR-004 y la constitución v1.1.0. `src/adapters/outbound/` no necesita `ruff.toml` propio: es la
  única capa autorizada para el driver.
- **Alternatives considered**: Exceptuar `postgres_repository.py` por ruta en la prueba `ast` —
  menos explícito que un conjunto de drivers permitidos y esconde la regla; no tocar las puertas y
  aceptar el rojo — vetado por el Principio IV.

## D9 — Estrategia de pruebas BDD sin daemon ni servidor

- **Decision**: `tests/test_spec_004_runtime_health.py` mapea 1:1 los escenarios del spec con
  `TestClient` (FastAPI) y `CliRunner` (Typer): `/health` 200 con SQLite `:memory:` (US1-esc2);
  `/health` 503 y CLI exit 1 con un doble de prueba cuyo `check_health()` retorna `False`
  (US2-esc1/2, US4-esc2); paridad web/terminal comparando los cuerpos JSON campo por campo sobre
  el mismo servicio inyectado (US4-esc1); `create_repository` con `postgresql://`/`postgres://` →
  instancia de `PostgresIncidentRepository`, `sqlite:///` y ausencia → SQLite, esquema desconocido
  →
  `ValueError` (US3-esc1/2/3); cumplimiento de `IncidentRepositoryPort` (`Protocol`
  `runtime_checkable`) por ambas implementaciones sin servidor (US3); y verificación estructural de
  `Dockerfile`, `.dockerignore` y `docker-compose.yml` leyendo los archivos y afirmando el
  contenido clave (imagen base `python:3.12-slim`, `uv`, `pg_isready`, `depends_on` con
  `service_healthy`, `DATABASE_URL` apuntando a `db`, `postgres:16-alpine`, volumen) (US5).
  Fixtures
  nuevas en `tests/conftest.py`: `health_service`/`health_client`/`health_cli_app` (repositorio
  `:memory:`) y un doble no-disponible.
- **Rationale**: Principio V y RNF-002: la suite pasa sin daemon Docker ni PostgreSQL levantado;
  los escenarios se recorren por cada adaptador primario con sus herramientas de prueba; la
  validación en vivo de contenedores es manual (quickstart) y la estructural no exige daemon. El
  doble de prueba ejerce el contrato negativo (FR-002) sin depender de una caída real de red; el
  chequeo del Protocol sin servidor es posible gracias a la conexión diferida (D2).
- **Alternatives considered**: testcontainers o PostgreSQL en CI — descartado por el spec: ninguna
  prueba automatizada exige contenedores (RNF-002); probar solo HTTP y dejar la CLI sin escenario —
  rompería la paridad obligatoria; mock del endpoint en vez del puerto — probaría el mock, no la
  delegación del caso de uso.

## D10 — Gobernanza documental del cambio

- **Decision**: Al implementar: (1) `uv add "psycopg[binary]"` declara la dependencia en
  `pyproject.toml` (versión mínima, justificada por ADR-004); (2) `AGENTS.md` documenta el runtime
  dual (esquemas aceptados de `DATABASE_URL`, `GET /health`, CLI `health`, orquestación con
  `docker compose` y sus healthchecks) — la enmienda del Principio III exige actualizar
  `pyproject.toml` y `AGENTS.md` en el mismo cambio (constitución, Gobernanza); (3)
  `CONTEXT_LOG.md` se re-mide con `uv run python -m src.context_audit` y sus tablas se actualizan
  (cambia `src/`); (4) sin ADR nuevo ni enmienda adicional: ADR-004 ya respalda el motor y la
  constitución ya está en v1.1.0.
- **Rationale**: Definition of Done de la constitución (§3) y el bloque de "Pendiente en el mismo
  changeset" de la propia constitución: la enmienda v1.1.0 dejó explícito que `pyproject.toml` y
  `AGENTS.md` se actualizan junto con la implementación. Las tablas de tokens son mediciones
  reales,
  no estimaciones.
- **Alternatives considered**: Diferir `AGENTS.md` — vetado por la regla de enmienda; ADR nuevo
  para
  la imagen de contenedor — descartado: la topología ya es parte de la decisión de ADR-004; no
  re-medir `CONTEXT_LOG.md` — vetado por la constitución.
