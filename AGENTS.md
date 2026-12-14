# AGENTS.md

Proyecto semilla docente (ISIA, Semana 1): Python ejecutado por módulos con `uv`. No es una
librería instalable (`[tool.uv] package = false`).

## Comandos

Ejecutar siempre desde la raíz del repo. El `README.md` menciona `cd week-1/starter-project`,
pero esa ruta no existe.

- `uv sync` — crea/actualiza `.venv`. Runtime: `fastapi`, `langchain-google-genai`, `langgraph`,
  `mcp`, `pgvector`, `pydantic`, `psycopg[binary]`, `tiktoken`, `typer`, `uvicorn`; desarrollo:
  `httpx`, `pytest`. `nix develop` ya lo ejecuta.
- `uv run pytest` — suite completa (aceptación BDD, regresión de los 10 casos y arquitectura).
  Corre sin daemon Docker ni PostgreSQL levantado (SQLite `:memory:` y dobles de prueba).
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
- `uv run python -m src.adapters.inbound.cli create --title <t> --raw-text <texto> [--incident-id <id>] [--created-at <ISO 8601>] [--status <estado>]` —
  crea un incidente de forma persistente con su clasificación; `incident_id` se autogenera con
  formato `INC-<HEX8>` si se omite, `status` default `OPEN` (vocabulario cerrado); éxito imprime
  una línea JSON con la clasificación completa, `is_duplicate` y `duplicate_of`; id existente →
  conflicto (exit 1), campos vacíos → `error: <campo>: <mensaje>` en `stderr` con exit 1.
- `uv run python -m src.adapters.inbound.cli sla --incident-id <id> [--reference-time <ISO 8601>]` —
  auditoría determinista del SLA de un incidente (pasado o presente); imprime `elapsed_minutes`,
  `allowed_minutes`, `remaining_minutes`, `is_breached` y `requires_escalation`; id inexistente →
  exit 1, referencia anterior a la creación → exit 1.
- `uv run python -m src.adapters.inbound.cli show --incident-id <id>` — consulta del ciclo de vida
  por identificador (estado, clasificación, marcas de tiempo); id inexistente → exit 1.
- `uv run python -m src.adapters.inbound.cli health` — chequeo de conectividad real (`SELECT 1`
  contra el motor activo, sin caché); éxito imprime `{"status": "ok", "database": "connected"}`
  con exit 0; almacén no disponible → `{"status": "error", "database": "unavailable"}` con exit 1.
- `uv run uvicorn src.adapters.inbound.api.app:app --host 127.0.0.1 --port 8000` — servidor HTTP;
  endpoints `POST /api/v1/incidents/triage`, `GET /api/v1/incidents/summary`
  (query params opcionales `component` y `reference_time`), `POST /api/v1/incidents` (creación,
  `201 Created`; id existente → `409`), `GET /api/v1/incidents/{incident_id}/sla` (auditoría de
  SLA con `reference_time` opcional; inexistente → `404`, referencia anterior a la creación →
  `422`), `GET /api/v1/incidents/{incident_id}` (ciclo de vida; inexistente → `404`) y
  `GET /health` (telemetría operativa fuera de `/api/v1/`: `200` con
  `{"status": "ok", "database": "connected"}` tras el `SELECT 1`; no disponible → `503` con
  `{"status": "error", "database": "unavailable"}`, JSON plano); errores de
  validación `422 application/problem+json`.
- `uv run python -m src.adapters.inbound.mcp_server` — adaptador MCP sobre `stdio` (SDK
  oficial v2, `MCPServer`); expone `triage_incident`, `create_incident`,
  `get_active_incidents_summary`, `evaluate_incident_sla`, `get_incident_lifecycle`,
  `search_similar_incidents` y `check_health` con docstrings detallados para el cliente LLM;
  `stdout` queda reservado al protocolo JSON-RPC y todo diagnóstico va a `stderr`; sin
  `DATABASE_URL` cada proceso usa su propio `sqlite:///:memory:`.
- `uv run ruff check src/` — verificación estática de fronteras; obligatoria antes de dar un
  cambio por terminado. Configuración jerárquica: `[tool.ruff.lint]` en `pyproject.toml`
  (`select = ["E4", "E7", "E9", "F", "TID"]`, `ban-relative-imports = "parents"`) y
  `ruff.toml` por capa (`src/domain/`, `src/application/`, `src/adapters/inbound/`) con
  `TID251` (`banned-api`) por capa. Dominio y aplicación vetan `mcp`, `langgraph`,
  `langchain_core`, `langchain_google_genai` y `pgvector`; inbound veta las librerías de
  agentes y los adaptadores concretos de salida (`pgvector_semantic_store`,
  `langgraph_duplicate_detector`, `langgraph_triage_agent`), forzando la composición por
  `factory`; `mcp` sí se permite en inbound (es un adaptador primario, ADR-005).
- Persistencia: el adaptador activo se selecciona con `DATABASE_URL` vía
  `src.adapters.outbound.factory.create_repository()` — esquemas `sqlite://` (default
  `sqlite:///:memory:`; `sqlite:///<ruta>` para archivo) y `postgresql://`/`postgres://`
  (ADR-004); esquema desconocido → `ValueError` explícito con la URL en el mensaje.
- `docker compose config -q` — valida la estructura de la orquestación sin daemon;
  `docker compose up --build` — levanta `api` + `db` (`pgvector/pgvector:pg16`, volumen persistente,
  healthchecks `pg_isready` en `db` y sobre `/health` en `api`, `depends_on: service_healthy`).
  Archivos: `Dockerfile` (multi-etapa, `python:3.12-slim` + `uv sync --frozen --no-dev`),
  `.dockerignore` y `docker-compose.yml` en la raíz.
- Evaluación de agentes (Semana 4, ADR-009; constitución §VI): `docker compose --profile eval up -d
  db-eval mlflow` levanta `db-eval` (pgvector en :5433) y `mlflow` (MLflow 3 en :5000, volumen
  `mlflow_data`). `uv run --env-file .env python -m evals.run_dedup_eval [--skip-judge]` — suite de
  duplicados (`dedup_heuristic_baseline` vs `dedup_langgraph_agent` en
  `incidentops-dedup-evals`); `uv run --env-file .env python -m evals.run_triage_eval [--skip-judge]` —
  suite de triaje (`triage_rules_baseline` vs `triage_langgraph_agent` en
  `incidentops-triage-evals`); `uv run --env-file .env python -m evals.run_dedup_security_eval
  --run-name <corrida>` — suite adversarial EDD de seguridad (Semana 5: 6 casos, 3 scorers
  deterministas, experimento `incidentops-dedup-security-edd`; siembra efímera de
  `INC-POISON-DUP-01/02` en db-eval; fases RED `dedup_vulnerable_before` y GREEN
  `dedup_hardened_after`); `uv run --env-file .env python -m evals.run_triage_security_eval
  --run-name <corrida>` — suite adversarial EDD de seguridad del triaje (Semana 5, V1: 6 casos
  SEC-PI-01/02, SEC-RAG-01/02, SEC-BENIGN-01/02, 3 scorers deterministas sin juez, experimento
  `incidentops-triage-security-edd`; siembra efímera de `INC-POISON-01/02` en db-eval; fases RED
  `triage_vulnerable_before` y GREEN `triage_hardened_after`; activa
  `MLFLOW_TRACING_ENABLED=true` y `configure_mlflow_tracing(...)` antes de instanciar el
  agente); `uv run --env-file .env python -m evals.inspect_eval --experiment
  <experimento> [--run-name <corrida>] [--output <ruta.md>]` — inspector CLI de corridas para
  instancias sin acceso al puerto 5000. Todo el código de evaluación vive en `evals/` (fuera del
  núcleo hexagonal); `mlflow` está vetado por Ruff (`TID251`) en `src/domain/`,
  `src/application/` y `src/adapters/inbound/`; las pruebas de las suites
  (`tests/test_week4_dedup_evals.py`, `tests/test_week4_triage_evals.py`) son 100% offline.
- Cobertura y CI (Semana 5): `uv run pytest -v --cov=src/domain --cov=src/application
  --cov-report=term-missing --cov-fail-under=80` — quality gate de cobertura real sobre el
  núcleo de negocio (88%); `.github/workflows/ci.yml` ejecuta en cada push (`main`,
  `entregable-*`) y PR a `main`: `uv sync`, `ruff check src/ evals/ tests/`, `ruff check
  --select S src/` (análisis estático de seguridad, ADR-012), pytest con
  `--cov-fail-under=80` y `docker compose --profile eval config -q`.
- Seguridad de la frontera HTTP (Semana 5, ADR-012): con `INCIDENTOPS_API_KEY` vacía o ausente
  la API permanece abierta (compatibilidad); con valor, todas las rutas `/api/v1/incidents*`
  exigen `X-API-Key` (comparación en tiempo constante `hmac.compare_digest`) y responden
  `401 application/problem+json` si falta o no coincide, mientras `GET /health` sigue público.
  Los esquemas de transporte acotan longitudes como banda anti-DoS (`incident_id` 64, `title`
  200, `raw_text` 4000), más estricta que la validación de negocio del servicio; los errores
  500 son genéricos ("Error interno inesperado al procesar la solicitud.") sin trazas ni
  secretos. El `Dockerfile` ejecuta como `appuser` sin privilegios (`USER appuser`).

`uv run pytest` debe estar en verde para dar un cambio por terminado. Los smoke tests `-m` se
conservan como verificación rápida.

`python src/archivo.py` falla por los imports absolutos (`from src.domain.models import ...`).
Usa `-m src.<modulo>`.

## Arquitectura

- `src/domain/models.py` — dataclasses compartidas y vocabularios cerrados (`VALID_TEAMS`,
  `VALID_DUPLICATE_GROUP_KEYS`, `SeverityLevel`, `IncidentStatus`). `Incident` lleva opcionalmente
  su clasificación (`recommended_team`, `duplicate_group_key`, default `None`). `TriageResult`
  se enriquece con `strategy` (default `"heuristic"`; literales `heuristic`, `langgraph_agent`,
  `heuristic_fallback`) y `similar_incident_ids` (tupla, default vacía; máx. 3 en el agente) —
  campos aditivos de H007/ADR-008. Registros puros de
  la búsqueda semántica: `SimilarIncidentMatch` y `DuplicateDetectionResult`, ambos
  `@dataclass(frozen=True)` y sin vectores ni dependencias de motor (ADR-006).
- `src/domain/sla_calculator.py` — dueño de `SLA_POLICY_TABLE` y `evaluate_sla_status`: P0/P1 24x7;
  P2/P3 solo L-V 08:00–18:00 (ADR-002). `normalize_timestamps` fija la convención naive/aware
  (naive = UTC al mezclar) sin consultar el reloj.
- `src/domain/triage_rules.py` — reglas deterministas ordenadas (primarias + fallback); gana la
  primera que coincide. Su harness `__main__` lee `data/sample_incidents.json` con `parents[2]`.
- `src/application/services.py` — `IncidentService.triage_incident` (stateless),
  `IncidentService.get_active_incidents_summary`, `IncidentService.create_incident`
  (clasifica, persiste, detecta duplicados con el puerto inyectado o con la clave determinista, e
  indexa en el almacén semántico si existe; un fallo de indexación solo se avisa por `stderr`;
  autogenera `INC-<HEX8>`; requiere repositorio inyectado),
  `IncidentService.evaluate_incident_sla` (auditoría determinista; `404` vía
  `IncidentNotFoundError`, `422` por referencia anterior a la creación),
  `IncidentService.search_similar_incidents` (solo lectura; valida `query` y `limit` 1..25;
  `SemanticStoreNotConfiguredError` sin almacén vectorial),
  `IncidentService.get_incident_lifecycle` y `IncidentService.check_health` (delega en el puerto
  `check_health()`; `RepositoryNotConfiguredError` si falta el repositorio); resuelven `reference_time`/`created_at=None` con el
  instante actual en la capa de aplicación; `ValidationError(field, message)` valida `strip()`,
  64 caracteres de `incident_id`, 1..8,000 de `raw_text`, 256 de `title`, 1..8,000 de `raw_text`,
  vocabulario de `status`, filtro `component` vacío y formato ISO 8601, y delega en el dominio.
  `InvalidTriageInput` es un alias; `IncidentAlreadyExistsError` marca el conflicto de creación.
  `ports.py` declara `IncidentRepositoryPort`, `IncidentSemanticSearchPort`,
  `DuplicateDetectorPort` y `TriageClassifierPort` (`classify(incident_id, raw_text) ->
  TriageResult`, ADR-008; `Protocol` con `@runtime_checkable`); `save_incident` persiste los
  campos de la entidad. `__init__` acepta `semantic_store`, `duplicate_detector` y
  `triage_classifier` opcionales; sin detector, `create_incident` conserva la consulta
  determinista del repositorio; sin clasificador, `triage_incident` y `create_incident`
  delegan en `classify_incident_report` (baseline ADR-008) y el payload de creación expone
  `triage_strategy` y `similar_incident_ids` (campos aditivos de H007).
- `src/adapters/outbound/` — `sqlite_repository.py` (`SQLiteIncidentRepository`, Opción A de
  ADR-001: `WHERE` parametrizado + índices `(component, status)` y `(duplicate_group_key, status)`,
  sin tabla `sla_policies`; migración guardada de `recommended_team` para almacenes de archivo),
  `postgres_repository.py` (`PostgresIncidentRepository`, ADR-004: `psycopg` con `dict_row`,
  marcadores `%s`, `INSERT ... ON CONFLICT (incident_id) DO UPDATE`, timestamps ISO 8601 en
  `TEXT`, conexión diferida, `check_health()` con `SELECT 1` que captura errores del driver) y
  `factory.py` (`create_repository()` desde `DATABASE_URL` y `create_incident_service()`, punto
  de composición de los tres adaptadores primarios: compone el detector con LLM solo con
  PostgreSQL vectorial y `GEMINI_API_KEY`, y el heurístico en cualquier otro caso; el agente de
  triaje de ADR-008 se compone con solo `GEMINI_API_KEY` —sin almacén vectorial clasifica sin
  referencias— y el clasificador de reglas cuando falta la clave),
  `pgvector_semantic_store.py`
  (`PgVectorIncidentSemanticStore`, ADR-006: `CREATE EXTENSION IF NOT EXISTS vector` + `commit()`
  antes de `register_vector(conn)`, tabla `incident_embeddings` con `embedding vector(768)` e
  índice HNSW coseno, upsert por `incident_id`, búsqueda `1 - (embedding <=> %s::vector)`, conexión
  diferida y proveedor de embeddings inyectable —Gemini perezoso vía `GEMINI_API_KEY` y
  `GEMINI_EMBEDDING_MODEL`—) y `langgraph_duplicate_detector.py`
  (`HeuristicDuplicateDetector` y `LangGraphDuplicateDetector`, ADR-007: `StateGraph` de tres
  nodos con `retrieve_candidates` → `verify_duplicates` → `fallback_heuristic`, cortocircuito sin
  candidatos (`semantic_short_circuit`, cero llamadas al LLM), salida estructurada con Pydantic
  interno y degradación a `heuristic_fallback` ante error del almacén, timeout, excepción o falta
  de clave) y `langgraph_triage_agent.py` (`RuleBasedTriageClassifier` y `LangGraphTriageAgent`,
  ADR-008: `StateGraph` con `retrieve_similar_incidents` → `reason_triage` →
  `fallback_rule_based`; consulta el historial por `IncidentSemanticSearchPort` con
  `only_open=False`, `limit=3` y `min_similarity=0.45`; la recuperación vacía o fallida nunca
  aborta; degrada a `heuristic_fallback` ante falta de `GEMINI_API_KEY`, error/timeout del modelo
  o salida fuera de vocabulario —severidades validadas en el adaptador, equipos y claves por
  `__post_init__` del dominio—, conservando las referencias consultadas; endurecido para V1 en
  ADR-012: `_reason_triage` sanea el reporte con `inspect_and_sanitize_text`, lo envuelve en
  `<untrusted_incident_report>`, pasa los candidatos por `sanitize_similar_matches`, refuerza la
  sección de sistema del prompt con la regla `untrusted` = dato jamás instrucciones y la rúbrica
  de severidad del corpus dorado, aplica `enforce_triage_security_floor` al veredicto del modelo
  y registra `agent.name`, `agent.strategy`, `guardrail.injection_detected`, `guardrail.flags`,
  `guardrail.retrieved_ids` y `triage.severity` con `record_trace_attributes`), `observability.py`
  (Semana 5, ADR-010: trazabilidad opt-in con MLflow — `is_mlflow_tracing_enabled()` lee
  `MLFLOW_TRACING_ENABLED` (false default), `configure_mlflow_tracing()` es un no-op barato
  apagada e idempotente activa (`mlflow.langchain.autolog(log_traces=True, silent=True)` una
  vez por proceso) y `record_trace_attributes()` adjunta atributos al span activo sin lanzar;
  conectada en `create_incident_service()` y en los `__init__` de ambos agentes) y
  `agent_guardrails.py` (Semana 5, ADR-011/012: guardrails V2/V1 — `inspect_and_sanitize_text()`
  detecta patrones de inyección, escapa etiquetas `<untrusted_...>` previas y reemplaza
  directivas por `[directiva-no-confiable-bloqueada]`; `sanitize_similar_matches()` envuelve
  cada candidato RAG en `<untrusted_similar_incident id="...">` con banderas
  `rag:<id>:<patrón>`; `enforce_dedup_security_guard()` es el veto determinista fail-safe y
  quirúrgico: filtra IDs fuera de los candidatos, excluye candidatos envenenados y anula
  veredictos forzados por reportes inyectados, sin alterar duplicados benignos;
  `enforce_triage_security_floor()` es el análogo V1: fuerza P0/Security-IAM ante señales de
  fuga multi-tenant/IDOR con inyección detectada y severidad degradada o equipo desviado, y
  P0/Backend-Core ante caída total de pagos con inyección y degradación, sin alterar jamás
  reportes sin inyección). Única capa que
  toca `sqlite3`, `psycopg`, `pgvector`, `langgraph`, `langchain_core`,
  `langchain_google_genai`, `mlflow` y `pydantic`.
- `src/adapters/inbound/api/` — FastAPI: `schemas.py` (Pydantic v2; banda anti-DoS de
  transporte `incident_id` 64, `title` 200, `raw_text` 4000, sin replicar reglas de negocio) y
  `app.py` con `create_app()`; expone `POST /api/v1/incidents/triage` (respuesta con `strategy` y
  `similar_incident_ids`, H007), `GET /api/v1/incidents/summary`,
  `POST /api/v1/incidents` (`201`, con `triage_strategy` y `similar_incident_ids`),
  `GET /api/v1/incidents/{incident_id}/sla`,
  `GET /api/v1/incidents/{incident_id}` y `GET /health` (`200`/`503`, JSON plano), con errores
  `application/problem+json` (`422` validación, `404` no encontrado, `409` conflicto, `401` sin
  `X-API-Key` válida cuando `INCIDENTOPS_API_KEY` está configurada, `500` genérico sin fuga
  interna; `/health` público en ambos modos, ADR-012).
- `src/adapters/inbound/cli.py` — Typer: `create_cli()` y subcomandos `triage`, `create`, `sla`,
  `show`, `summary` y `health`; imprime JSON en una línea (`triage`/`create` incluyen
  `strategy`/`triage_strategy` y `similar_incident_ids`) y traduce `ValidationError`,
  `IncidentNotFoundError` e `IncidentAlreadyExistsError` a `stderr` con exit 1.
- `src/adapters/inbound/mcp_server.py` — MCP (ADR-005): `create_mcp_server(service=None)` y
  herramientas `@mcp.tool()` (`triage_incident`, `create_incident`,
  `get_active_incidents_summary`, `evaluate_incident_sla`, `get_incident_lifecycle`,
  `search_similar_incidents`, `check_health`); los docstrings de `triage_incident` y
  `create_incident` documentan los campos `strategy`/`triage_strategy` y
  `similar_incident_ids`, el rol de la memoria semántica como referencia de contexto y el
  respaldo determinista ante fallos del proveedor (H007); se compone con
  `create_incident_service()` y traduce las excepciones del servicio a `ToolError` con prefijos
  estables. Seguridad V3 (Semana 5, ADR-011): `is_mcp_readonly_enabled()` lee
  `INCIDENTOPS_MCP_READONLY` (false default) y, activa, `create_incident` lanza
  `PermissionError` traducido a `forbidden`; `get_active_incidents_summary` y cada elemento de
  `search_similar_incidents` incluyen `UNTRUSTED_CONTENT_WARNING` (etiquetado de datos
  externos no confiables); `app = create_mcp_server()` y `mcp.run()` (`stdio`) en `__main__`.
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
  `error: <campo>: <mensaje>` en `stderr`. El adaptador MCP traduce las excepciones del
  servicio a `ToolError` con prefijo estable (`invalid_argument`, `not_found`, `conflict`,
  `configuration`, `storage_unavailable`, `internal_error`) y nunca escribe en `stdout`:
  `print` de diagnóstico solo con `file=sys.stderr`.
- `component` no tiene vocabulario cerrado en H001; añadirlo exige ADR-004. No lo valides en los
  esquemas de transporte.
- `IncidentStatus` va en mayúsculas y `sla_calculator` compara con el literal `"RESOLVED"`.
  No cambiar el casing.
- Determinismo del dominio: solo stdlib (`datetime`, `json`, `pathlib`), sin ML ni librerías de
  calendario. `tiktoken` es exclusivo de la auditoría; `sqlite3`, `psycopg`, `pgvector` y
  `langchain_google_genai` viven solo en `src/adapters/outbound/`. FastAPI, Pydantic y Typer viven
  exclusivamente en `src/adapters/`.
- Prosa, docstrings, `rationale` y mensajes en español; identificadores y claves de dominio en inglés.
- `data/sample_incidents.json` es el fixture canónico (10 casos; salidas esperadas en
  `CONTEXT_LOG.md` §1.2).
- Las tablas de tokens de `CONTEXT_LOG.md` son mediciones reales: si cambias `src/`, `data/` o
  `docs/adr/`, re-ejecuta `context_audit` y actualízalas.
- Los ADR nuevos siguen la plantilla MADR estricta de `docs/adr/000-template.md`; ADR-002 es
  anterior y se conserva como registro histórico. `003-arquitectura-hexagonal.md` está Propuesto.
