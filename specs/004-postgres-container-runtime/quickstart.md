# Quickstart: Runtime en contenedores con PostgreSQL y chequeo de salud real (H004)

**Fecha**: 2026-11-24 | **Spec**: [spec.md](spec.md) | **Contratos**: [http.md](contracts/http.md),
[cli.md](contracts/cli.md)

Guía de validación end-to-end de la capacidad. Los detalles de implementación viven en `tasks.md`
(fase siguiente); aquí solo se valida el comportamiento observable.

## Prerrequisitos

- Python ≥ 3.10 gestionado con `uv`; entorno preparado con `uv sync` (incluye `psycopg[binary]`).
- La suite automatizada NO exige Docker ni PostgreSQL: corre sobre SQLite `:memory:` y dobles
  (RNF-002). La validación en vivo de contenedores (§5) es manual y opcional.
- Para la orquestación: Docker con `docker compose` (solo §5).

## 1. Suite completa (incluye los escenarios BDD de H004)

```bash
uv run pytest -v
```

**Esperado**: toda la suite en verde, incluyendo `tests/test_spec_004_runtime_health.py`:
`/health` 200 con SQLite `:memory:`, `/health` 503 y CLI exit 1 con el doble no-disponible,
selección de motor por `create_repository` (PostgreSQL/SQLite/default/fallo explícito),
cumplimiento
de `IncidentRepositoryPort` por ambos adaptadores sin servidor, paridad web/terminal del chequeo y
verificación estructural de `Dockerfile`/`.dockerignore`/`docker-compose.yml`.

## 2. Verificación estática de fronteras

```bash
uv run ruff check src/
uv run pytest tests/test_architecture.py -v
```

**Esperado**: Ruff en verde con la configuración jerárquica recalibrada (`psycopg` vetado en
dominio, aplicación e inbound; baneo del repositorio PostgreSQL concreto en inbound) y la prueba de
arquitectura `ast` en verde (`psycopg` permitido solo en `src/adapters/outbound/`).

## 3. Validación manual por CLI (sin contenedores)

```bash
uv run python -m src.adapters.inbound.cli health
```

**Esperado**: exit 0 y una línea JSON `{"status":"ok","database":"connected"}` — el chequeo ejecutó
un `SELECT 1` real contra el motor activo (SQLite `:memory:` por defecto).

Selección de motor explícita (ambas fallan sin servidor PostgreSQL, pero **seleccionan** el motor
correcto antes de conectar):

```bash
DATABASE_URL=postgresql://usuario:clave@localhost:5432/incidentops \
  uv run python -m src.adapters.inbound.cli health
DATABASE_URL=mysql://no-soportado uv run python -m src.adapters.inbound.cli health
```

**Esperado**: la primera reporta la base como no disponible (exit 1, no hay motor levantado); la
segunda falla en el arranque con el mensaje explícito `Esquema de DATABASE_URL no soportado: ...`
(FR-004): nunca se adivina el motor.

## 4. Validación manual por HTTP (sin contenedores)

```bash
uv run uvicorn src.adapters.inbound.api.app:app --host 127.0.0.1 --port 8000
curl -s http://127.0.0.1:8000/health
```

**Esperado**: `200 OK` con `{"status":"ok","database":"connected"}`. Repetir la consulta tras
borrar el archivo de un almacén de archivo (`DATABASE_URL=sqlite:///<ruta>`) refleja la caída en la
siguiente consulta (FR-005, sin caché).

## 5. Orquestación en dos contenedores (manual, requiere Docker)

```bash
docker compose config   # validación estructural, sin daemon levantado
docker compose up --build
```

**Esperado**:

1. `docker compose config` valida la estructura sin levantar nada (US5-esc5).
2. `db` (`postgres:16-alpine`) pasa su healthcheck `pg_isready` y solo entonces arranca `api`
   (`depends_on: service_healthy`, US5-esc2).
3. Tras el arranque, el healthcheck de `api` sobre `/health` confirma conectividad real:

   ```bash
   curl -s http://127.0.0.1:8000/health
   ```

   → `{"status":"ok","database":"connected"}` (US5-esc3): el `SELECT 1` se ejecutó contra la base
   dedicada.

4. Crear un incidente, reiniciar los contenedores (`docker compose down && docker compose up`) y
   consultarlo: los datos sobreviven gracias al volumen persistente (US5-esc4).

5. `docker compose down -v` al terminar para limpiar volúmenes si se desea.

## 6. Criterios de aceptación verificables

- Toda consulta de salud con conectividad disponible responde `ok`/`connected` tras un `SELECT 1`
  real (FR-001, SC-001).
- Toda consulta con el motor inaccesible responde `503`/exit 1 con `error`/`unavailable`: cero
  falsos positivos de salud (FR-002, SC-002).
- La suite completa pasa sin daemon Docker ni PostgreSQL levantado (RNF-002, SC-003).
- Misma `DATABASE_URL` → mismo motor; esquema desconocido → fallo explícito (FR-003/FR-004,
  SC-005).
- Ambas interfaces (HTTP y CLI) reportan el mismo estado para el mismo almacén (FR-006).
- El entorno completo levanta con un solo comando de orquestación (FR-008, SC-004).

## Cierre del cambio (Definition of Done de la constitución)

1. `uv run pytest` en verde.
2. `uv run ruff check src/` en verde.
3. Prueba de arquitectura en verde (recalibrada para `psycopg`, research D8).
4. `AGENTS.md` documenta el runtime dual (`DATABASE_URL`, `/health`, CLI `health`, orquestación) —
   exigido por la regla de enmienda del Principio III (constitución, Gobernanza).
5. `CONTEXT_LOG.md` re-medido con `uv run python -m src.context_audit` y sus tablas actualizadas
   (cambió `src/`).
