# AGENTS.md

Proyecto semilla docente (ISIA, Semana 1): Python ejecutado por módulos con `uv`. No es una
librería instalable (`[tool.uv] package = false`).

## Comandos

Ejecutar siempre desde la raíz del repo. El `README.md` menciona `cd week-1/starter-project`,
pero esa ruta no existe.

- `uv sync` — crea/actualiza `.venv`. Runtime: `fastapi`, `pydantic`, `tiktoken`, `typer`,
  `uvicorn`; desarrollo: `httpx`, `pytest`. `nix develop` ya lo ejecuta.
- `uv run pytest` — suite completa (aceptación BDD, regresión de los 10 casos y arquitectura).
- `uv run python -m src.sla_calculator` — smoke test real: 5 casos borde; lanza `AssertionError`
  (exit ≠ 0) si falla.
- `uv run python -m src.triage_rules` — clasifica los 10 incidentes y agrupa duplicados; sin asserts.
- `uv run python -m src.context_audit --symbol <simbolo>` — tokens glob/read vs grep/read vs AST.
  `--compare-formats` compara JSON/YAML/CSV.
- `uv run python -m src.incident_repository --records 1000 --iterations 2` — benchmark SQLite;
  bajar los flags para iterar rápido.
- `uv run python -m src.adapters.inbound.cli triage --incident-id INC-1001 --raw-text "..."` —
  adaptador CLI; éxito imprime una línea JSON, errores de validación van a `stderr` con exit 1.
- `uv run python -m src.adapters.inbound.cli summary [--component <valor>] [--reference-time <ISO 8601>]` —
  resumen de solo lectura de incidentes activos (`OPEN`, `IN_PROGRESS`, `ESCALATION_REQUIRED`);
  imprime una línea JSON con `total_active`, `breached_count` e `incidents`; almacén vacío o sin
  coincidencias → ceros con exit 0.
- `uv run uvicorn src.adapters.inbound.api.app:app --host 127.0.0.1 --port 8000` — servidor HTTP;
  endpoints `POST /api/v1/incidents/triage` y `GET /api/v1/incidents/summary`
  (query params opcionales `component` y `reference_time`; errores `422 application/problem+json`).
- `uv run ruff check src/` — verificación estática de fronteras; obligatoria antes de dar un
  cambio por terminado. Configuración jerárquica: `[tool.ruff.lint]` en `pyproject.toml`
  (`select = ["E4", "E7", "E9", "F", "TID"]`, `ban-relative-imports = "parents"`) y
  `ruff.toml` por capa (`src/domain/`, `src/application/`, `src/adapters/inbound/`) con
  `TID251` (`banned-api`) por capa.
- Persistencia: el adaptador activo se selecciona con `DATABASE_URL` (default
  `sqlite:///:memory:`; `sqlite:///<ruta>` para archivo) vía
  `src.adapters.outbound.factory.create_repository()`.

`uv run pytest` debe estar en verde para dar un cambio por terminado. Los smoke tests `-m` se
conservan como verificación rápida.

`python src/archivo.py` falla por los imports absolutos (`from src.domain.models import ...`).
Usa `-m src.<modulo>`.

## Arquitectura

- `src/domain/models.py` — dataclasses compartidas y vocabularios cerrados (`VALID_TEAMS`,
  `VALID_DUPLICATE_GROUP_KEYS`, `SeverityLevel`, `IncidentStatus`).
- `src/domain/sla_calculator.py` — dueño de `SLA_POLICY_TABLE` y `evaluate_sla_status`: P0/P1 24x7;
  P2/P3 solo L-V 08:00–18:00 (ADR-002).
- `src/domain/triage_rules.py` — reglas deterministas ordenadas (primarias + fallback); gana la
  primera que coincide. Su harness `__main__` lee `data/sample_incidents.json` con `parents[2]`.
- `src/application/services.py` — `IncidentService.triage_incident` (stateless) y
  `IncidentService.get_active_incidents_summary` (requiere repositorio inyectado; resuelve
  `reference_time=None` con el instante actual en la capa de aplicación); `ValidationError(field, message)`
  valida `strip()`, 64 caracteres de `incident_id`, 1..8,000 de `raw_text`, filtro `component`
  vacío y formato ISO 8601 de `reference_time`, y delega en el dominio. `InvalidTriageInput`
  es un alias. `ports.py` declara `IncidentRepositoryPort` (`Protocol`).
- `src/adapters/outbound/` — `sqlite_repository.py` (`SQLiteIncidentRepository`, Opción A de
  ADR-001: `WHERE` parametrizado + índice `(component, status)`, sin tabla `sla_policies`) y
  `factory.py` (`create_repository()` desde `DATABASE_URL`). Única capa que toca `sqlite3`.
- `src/adapters/inbound/api/` — FastAPI: `schemas.py` (Pydantic v2) y `app.py` con
  `create_app()`; expone `POST /api/v1/incidents/triage` y
  `GET /api/v1/incidents/summary`, con errores `application/problem+json`.
- `src/adapters/inbound/cli.py` — Typer: `create_cli()` y subcomando `triage`; imprime JSON en
  una línea y traduce `ValidationError` a `stderr` con exit 1.
- `src/models.py`, `src/triage_rules.py`, `src/sla_calculator.py` — shims de compatibilidad que
  reexportan desde `src/domain/`; conservan los comandos `-m` y los imports heredados.
- `src/incident_repository.py` — SQLite heredado; importa la tabla de SLA y el evaluador desde
  `src.domain`. Mantiene la deuda intencional de `get_active_incidents_summary`
  (optimización diseñada en ADR-001, Propuesto).
- `src/context_audit.py` — mide tokens con `tiktoken`; escanea recursivamente `src/**/*.py`,
  `data/*.json` y `docs/adr/*.md`.

`get_active_incidents_summary` tiene deuda técnica **intencional** (full scan + N+1). Solo
optimizarla si la tarea lo pide explícitamente.

ADR-003 sigue **Propuesto** como registro de diseño, pero la constitución §2 lo hace vinculante:
`src/domain/` no importa frameworks, `sqlite3`, `typer`, `fastapi` ni `src.adapters`;
`src/application/` solo depende del dominio y de la stdlib; los adaptadores dependen hacia dentro.
`tests/test_architecture.py` verifica esa dirección con `ast`. El código heredado del `src/` plano se
conserva: `models.py`, `triage_rules.py` y `sla_calculator.py` como shims; `incident_repository.py`
y `context_audit.py` siguen ahí como legado. No se le añaden capacidades nuevas al legado.

## Restricciones no obvias

- `TriageResult.__post_init__` lanza `ValueError` si `recommended_team` o `duplicate_group_key` no
  están en los frozensets de `models.py`. Al añadir un equipo o clave, actualiza el frozenset **y**
  las reglas.
- `IncidentService` es el único punto de validación de entrada: HTTP y CLI no replican reglas.
  HTTP traduce `ValidationError` a 422 `application/problem+json`; la CLI a exit 1 con
  `error: <campo>: <mensaje>` en `stderr`.
- `component` no tiene vocabulario cerrado en H001; añadirlo exige ADR-004. No lo valides en los
  esquemas de transporte.
- `IncidentStatus` va en mayúsculas y `sla_calculator` compara con el literal `"RESOLVED"`.
  No cambiar el casing.
- Determinismo del dominio: solo stdlib (`datetime`, `json`, `pathlib`), sin ML ni librerías de
  calendario. `tiktoken` es exclusivo de la auditoría; `sqlite3` solo del repositorio legado.
  FastAPI, Pydantic y Typer viven exclusivamente en `src/adapters/`.
- Prosa, docstrings, `rationale` y mensajes en español; identificadores y claves de dominio en inglés.
- `data/sample_incidents.json` es el fixture canónico (10 casos; salidas esperadas en
  `CONTEXT_LOG.md` §1.2).
- Las tablas de tokens de `CONTEXT_LOG.md` son mediciones reales: si cambias `src/`, `data/` o
  `docs/adr/`, re-ejecuta `context_audit` y actualízalas.
- Los ADR nuevos siguen la plantilla MADR estricta de `docs/adr/000-template.md`; ADR-002 es
  anterior y se conserva como registro histórico. `003-arquitectura-hexagonal.md` está Propuesto.
