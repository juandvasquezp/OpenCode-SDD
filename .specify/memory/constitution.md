# Constitución de IncidentOps

- **Ámbito**: todo el repositorio (`src/`, `tests/`, `docs/`, configuración).
- **Carácter**: normativo. Esta constitución prevalece sobre cualquier ADR, práctica o convención
  que la contradiga; contradecirla exige enmendarla primero (ver Gobernanza).

Fija los principios no negociables del proyecto. `docs/ROADMAP.md` define el qué y en qué orden;
los ADR registran las decisiones estructurales que los materializan; `AGENTS.md` contiene la guía
operativa (comandos, rutas, trampas).

## Principios Fundamentales

### I. Dominio Determinista Único

- Triaje, severidad, SLA, estados y agrupación de duplicados se definen **una sola vez** en
  `src/domain/` (`models.py`, `triage_rules.py`, `sla_calculator.py`). Ninguna otra capa los
  reimplementa, los replica en tablas propias ni los recalcula "por conveniencia".
- El dominio usa exclusivamente la biblioteca estándar (`datetime`, `json`, `pathlib`). Quedan
  prohibidos el ML, las librerías de calendario y las fuentes de tiempo implícitas: toda
  evaluación recibe su `reference_time` explícito. `sqlite3` y `tiktoken` están vetados en el
  dominio; `tiktoken` queda confinado a la auditoría de contexto.
- El motor de triaje determinista por reglas (`classify_incident_report`) es el *baseline* y el
  mecanismo de respaldo obligatorio: reglas ordenadas donde gana la primera que coincide, con reglas
  primarias y un conjunto de respaldo (*fallback*) para reportes ambiguos. Un reporte sin regla
  aplicable es un error explícito, nunca una clasificación silenciosa.
- La clasificación puede provenir de un clasificador con IA que resida en `src/adapters/outbound/`
  e implemente `TriageClassifierPort` (ADR-008), con respaldo determinista garantizado: ante
  cualquier fallo, sin conexión o sin cuota del proveedor, la clasificación degrada automáticamente
  al motor de reglas en todos los canales. El clasificador con IA se prueba con pruebas
  automatizadas 100% offline mediante dobles de prueba.
- El dominio (`src/domain/`) permanece 100% puro y determinista: conserva
  `classify_incident_report` como respaldo y no incorpora SDKs de LLM, LangGraph ni MCP.
- Los vocabularios son cerrados: severidades (`P0`–`P3`), estados en mayúsculas (`OPEN`,
  `IN_PROGRESS`, `ESCALATION_REQUIRED`, `RESOLVED`), equipos y `duplicate_group_key`. Añadir un
  equipo o una clave exige actualizar el vocabulario **y** las reglas en el mismo cambio; toda
  clasificación —de reglas o del clasificador con IA— se valida al construirse y falla ruidosamente
  fuera del vocabulario.

### II. Arquitectura Hexagonal Estricta

ADR-003 es vinculante desde la ratificación de esta constitución: el destino hexagonal y la
dirección de dependencias no son opcionales, aunque la migración sea incremental.

- `src/domain/` no importa frameworks, `sqlite3`, `typer`, `fastapi` ni `src.adapters`.
- `src/application/` depende solo del dominio y de la biblioteca estándar: expone los casos de uso
  compartidos en `services.py` (`IncidentService`) y declara los puertos que necesita con
  `typing.Protocol` en `ports.py`; sin framework de inyección de dependencias.
- `src/adapters/inbound/` contiene los adaptadores primarios: REST (FastAPI) y CLI (Typer). Un
  futuro adaptador MCP se añade aquí reutilizando el mismo servicio, sin reimplementar triaje
  ni SLA.
- `src/adapters/outbound/` contiene los adaptadores secundarios que implementan los puertos de la
  aplicación; son intercambiables y el adaptador activo se selecciona por configuración
  (`DATABASE_URL`). Incorporar un motor nuevo (p. ej. PostgreSQL en H004) exige su propio ADR
  previo; la selección por configuración no sustituye la gobernanza.
- Los adaptadores solo traducen, validan y serializan en la frontera; toda decisión de negocio se
  delega en el dominio o en el caso de uso compartido.

### III. Gobernanza de Herramientas

- Python ≥ 3.10 gestionado con `uv`; `uv sync` es el único mecanismo de preparación del entorno.
  Las dependencias se declaran en `pyproject.toml` con versión mínima y se justifican en el cambio
  que las introduce.
- REST: FastAPI + Pydantic v2. CLI: Typer. No se adoptan frameworks alternativos para las mismas
  funciones.
- Persistencia dual SQLite/PostgreSQL, **sin ORMs ni capas de abstracción pesadas**. SQLite
  (`sqlite3` de la biblioteca estándar) es el motor de desarrollo local y de las pruebas rápidas;
  PostgreSQL vía `psycopg[binary]`, con SQL parametrizado, es el motor del runtime de producción
  en contenedores. El adaptador activo se selecciona con `DATABASE_URL` (default
  `sqlite:///:memory:`). Los timestamps se serializan en ISO 8601 sobre columnas `TEXT` para
  conservar la paridad temporal entre motores. El acceso a datos vive en `src/adapters/outbound/`
  y se oculta tras un puerto. ADR-004 habilita el motor nuevo y reemplaza parcialmente la
  restricción de solo-`sqlite3` de ADR-001; la prohibición de ORMs de ADR-001 sigue vigente.

### IV. Verificación Estática de Fronteras

- `uv run ruff check src/` debe pasar en cada cambio; su fallo bloquea el cambio.
- La prueba de arquitectura basada en `ast` (`tests/test_architecture.py`) verifica la dirección
  de dependencias del Principio II y hace fallar la suite si se viola.
- La verificación estática y la prueba de arquitectura son complementarias: Ruff como puerta
  rápida de estilo e imports prohibidos, la prueba `ast` como verificación semántica de fronteras.

### V. Pruebas BDD Obligatorias

- Cada capacidad se especifica en BDD con escenarios `Given / When / Then` antes de implementarse,
  en español y con lenguaje de negocio.
- Las pruebas de aceptación automatizadas usan `pytest` y recorren esos escenarios por cada
  adaptador primario. `uv run pytest -v` en verde es condición necesaria para dar un cambio por
  terminado.
- El dominio se prueba sin I/O; los adaptadores secundarios, con `:memory:` o dobles de prueba.
  Los smoke tests `-m` se conservan como verificación rápida, no como sustituto de la suite.

### VI. Evaluación Sistemática de Agentes

- Todo código de evaluación reside **fuera del núcleo de negocio** (`evals/`); `mlflow` queda
  prohibido por Ruff (`TID251`) en `src/domain/`, `src/application/` y `src/adapters/inbound/`
  (ADR-009). Las evaluaciones en vivo ejecutan contra contenedores dedicados del perfil `eval`
  (`db-eval` + `mlflow`) y jamás alteran la base de datos operativa.
- Toda evaluación de agentes combina scorers deterministas sobre contratos estructurados con un
  LLM-as-a-Judge parametrizado (`GEMINI_JUDGE_MODEL`, separado del modelo del agente), exige
  pruebas unitarias 100% offline en `tests/` y requiere auditoría periódica de los veredictos del
  juez contra juicio humano (matriz de confusión y acuerdo simple, complementados con κ de Cohen
  cuando el desbalance de clases lo amerite).

### VII. Seguridad de Agentes y Fronteras

- Toda la lógica de saneamiento de prompts, delimitación de contenido no confiable y vetos de
  seguridad vive en `src/adapters/outbound/` (`agent_guardrails.py`); el dominio permanece 100%
  puro y jamás conoce conceptos de prompts, inyecciones o modelos de lenguaje (ADR-011,
  ADR-012).
- El contenido externo no confiable (reportes entrantes, incidentes históricos recuperados por
  búsqueda semántica) que entra a un prompt de agente se sanea y se delimita obligatoriamente
  con etiquetas `untrusted`; el que sale hacia un cliente LLM (MCP) se etiqueta con advertencia
  de dato no confiable.
- Los invariantes críticos del triaje se protegen con un veto determinista fail-safe en el
  adaptador: ninguna directiva inyectada puede degradar un incidente P0 (fuga
  multi-tenant/IDOR o caída total de pagos) ni desviarlo de su equipo, y los reportes benignos
  jamás se alteran (sin over-blocking).
- Mínimo privilegio por defecto: los adaptadores primarios pueden exigir credenciales por
  entorno (`INCIDENTOPS_API_KEY` con comparación en tiempo constante, `INCIDENTOPS_MCP_READONLY`)
  sin replicar reglas de negocio, y el contenedor de runtime ejecuta como usuario sin
  privilegios.
- Las compuertas de calidad y seguridad de CI son bloqueantes en cada cambio: cobertura mínima
  del núcleo (`--cov-fail-under=80`) y análisis estático de seguridad (`ruff --select S`).

## Reglas de Frontera y Persistencia

- Los esquemas de transporte (Pydantic, modelos de CLI) viven en el adaptador y se mapean a
  entidades de dominio; nunca cruzan hacia dentro.
- Toda interfaz (REST, CLI, futuro MCP) expone el mismo comportamiento observable; solo cambian
  serialización, códigos de salida y formato de error. `IncidentService` es el único punto de
  validación de entrada: HTTP y CLI no replican reglas.
- Los adaptadores de salida mantienen paridad permanente (ADR-004): mismo esquema, consultas
  semánticamente equivalentes y misma semántica de errores; solo cambia el marcador según el
  driver (`?` en SQLite, `%s` en PostgreSQL). Los timestamps se almacenan como ISO 8601 en
  columnas `TEXT` en ambos motores; el dominio (`normalize_timestamps`) sigue siendo el único
  dueño de la convención naive/aware.
- Tabla normativa de SLA (ADR-002), única y vigente:

  | Severidad | Resolución máxima | Cobertura       |
  | :-------- | ----------------: | :-------------- |
  | `P0`      |           60 min | 24x7            |
  | `P1`      |          240 min | 24x7            |
  | `P2`      |          480 min | L-V 08:00–18:00 |
  | `P3`      |         1440 min | L-V 08:00–18:00 |

- Horario hábil: lunes a viernes, 08:00–18:00 (600 min/día), sin feriados; sábados y domingos no
  consumen SLA. `is_breached` es verdadero solo si `elapsed_minutes > max_resolution_minutes`
  (estrictamente). Escalamiento preventivo al 75 %: `escalation_threshold_ratio = 0.75`; un
  incidente no `RESOLVED` requiere escalamiento al alcanzar el umbral **o** al incumplir.
- El código heredado del `src/` plano queda congelado: los shims (`models.py`, `triage_rules.py`,
  `sla_calculator.py`) reexportan desde `src/domain/`; `incident_repository.py` y
  `context_audit.py` siguen como legado. No se les añaden capacidades nuevas y ningún módulo
  nuevo copia su lógica. La deuda intencional de `get_active_incidents_summary` se conserva hasta
  que una tarea pida explícitamente optimizarla.
- Fuera de alcance (se definen al iniciar el hito correspondiente y no pueden contradecir los
  principios): contratos HTTP concretos, multi-tenancy y proveedor de nube. La autenticación
  opcional de la frontera HTTP y las compuertas de calidad/seguridad de CI quedaron definidas
  por el Principio VII (H009).

## Flujo de Desarrollo y Definition of Done

- `data/sample_incidents.json` es el fixture canónico (10 casos). Los mismos casos producen
  idénticas salidas (severidad, componente, equipo, clave y minutos) sin importar qué adaptador
  primario los invoque.
- Si cambian `src/`, `data/` o `docs/adr/`, se re-ejecuta `context_audit` y se actualizan las
  tablas de tokens de `CONTEXT_LOG.md`: son mediciones reales, no estimaciones.
- Un cambio está terminado cuando:
  1. Los escenarios BDD afectados pasan.
  2. `uv run pytest` está en verde.
  3. `uv run ruff check src/` está en verde.
  4. La prueba de arquitectura sigue en verde.
  5. ADR y constitución siguen siendo ciertos.
  6. `CONTEXT_LOG.md` se actualizó si cambiaron `src/`, `data/` o `docs/adr/`.

## Gobernanza

- Esta constitución prevalece sobre cualquier otra práctica; un ADR, una práctica o una convención
  que la contradiga exige enmendarla primero.
- Enmiendas:
  - Cambiar el Principio I exige un ADR aceptado (afecta comportamiento observable).
  - Cambiar el Principio II exige un ADR que reemplace a ADR-003.
  - Cambiar los Principios III–VII o las secciones de reglas y flujo exige actualizar
    `pyproject.toml` y `AGENTS.md` en el mismo cambio.
  - Toda enmienda actualiza versión y fechas del pie.
- Versionado del documento (semántico): MAJOR por eliminación o redefinición incompatible de
  principios; MINOR por principio o sección nueva, o guía materialmente ampliada; PATCH por
  clarificaciones y ajustes no semánticos.
- Revisión de cumplimiento: cada cambio verifica Ruff, la suite `pytest` y la prueba de
  arquitectura antes de darse por terminado. La guía operativa de runtime vive en `AGENTS.md`.

**Versión**: 1.4.0 | **Ratificada**: 2026-11-23 | **Última enmienda**: 2026-12-14
