# Research: Resumen de incidentes activos (H002)

**Fecha**: 2026-11-23 | **Spec**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md)

Fase 0 del plan: consolidación de las decisiones de diseño validadas con el equipo y contrastadas
contra la constitución, ADR-001, ADR-003 y los skills `hexagonal-architecture` y `bdd-acceptance`.

## D1 — Estrategia de consulta del adaptador SQLite

- **Decision**: Implementar `list_active_incidents` con la **Opción A de ADR-001**: predicados
  SQL parametrizados (`WHERE status IN (?, ?, ?) AND LOWER(component) = LOWER(?)`), índice
  compuesto `(component, status)` y **sin** tabla `sla_policies` en el adaptador nuevo. La
  evaluación de SLA (minutos, incumplimiento, escalamiento) la realiza exclusivamente
  `evaluate_sla_status` del dominio.
- **Rationale**: ADR-001 rechazó explícitamente el `INNER JOIN sla_policies` (su Opción B) por
  duplicar la fuente de verdad de las políticas al mezclar la tabla persistida con
  `SLA_POLICY_TABLE` del dominio, en conflicto con el Principio I de la constitución ("ninguna
  otra capa... las replica en tablas propias"). Al calcular el servicio con el dominio, la tabla
  de políticas es innecesaria en el adaptador nuevo; el índice compuesto y el filtrado SQL
  eliminan el full scan y el N+1 con el menor alcance posible. La insensibilidad a mayúsculas del
  filtro (clarificación del spec) se resuelve con `LOWER(component) = LOWER(?)`, manteniendo el
  parámetro `?` (sin concatenar texto SQL).
- **Alternatives considered**: (B) `INNER JOIN sla_policies` literal — descartada con el equipo
  por las razones de ADR-001; (C) Opción A conservando una lectura previa de `sla_policies` por
  paridad de esquema con el legado — descartada porque la lectura no se usaría para evaluar y
  añade una tabla réplica sin beneficio.

## D2 — Inyección del repositorio en `IncidentService`

- **Decision**: `IncidentService.__init__(self, repository: IncidentRepositoryPort | None = None)`
  con repositorio **opcional**. `triage_incident` no lo exige (comportamiento de spec-001
  intacto); `get_active_incidents_summary(component_filter, reference_time)` lanza un error
  explícito si el repositorio no fue inyectado. Los adaptadores inbound construyen
  `IncidentService(repository=create_repository())`.
- **Rationale**: Preserva la construcción sin argumentos usada por `app.py`, `cli.py` y
  `tests/test_domain_regression.py` (el triaje es stateless y no abre base de datos), a la vez
  que la firma del caso de uso nuevo coincide exactamente con la acordada en el spec. La
  dependencia apunta hacia dentro (aplicación → puerto propio), sin framework de inyección de
  dependencias (constitución, Principio II).
- **Alternatives considered**: Repositorio como parámetro de método — descartada por desviarse de
  la firma acordada; inyección obligatoria en el constructor — descartada porque rompería los
  tres puntos de construcción existentes sin necesidad.

## D3 — Resolución del tiempo de referencia

- **Decision**: `get_active_incidents_summary(component_filter, reference_time)` acepta
  `reference_time` como cadena ISO 8601, `datetime` o `None`; la cadena se valida en el caso de
  uso con `ValidationError("reference_time", "debe estar en formato ISO 8601")` (la validación se
  concentra en el servicio, FR-009); si es `None`, la capa de aplicación resuelve
  `datetime.now()` y pasa **siempre** una referencia explícita a `evaluate_sla_status`. Los
  adaptadores aceptan `reference_time` opcional en formato ISO 8601 y pasan la cadena tal cual
  al caso de uso.
- **Rationale**: FR-011 del spec fija el instante actual como default de la interfaz, mientras
  que el Principio I veta las fuentes de tiempo implícitas en la *evaluación*: el dominio nunca
  consulta el reloj; la aplicación resuelve el default en la frontera. Validar el formato en el
  servicio (y no en cada adaptador) mantiene a HTTP y CLI como traductores puros de
  `ValidationError` (422 `application/problem+json` / exit 1), sin replicar reglas. Así el
  resultado es determinista para una referencia dada (FR-008) y reproducible en pruebas.
- **Alternatives considered**: Exigir `reference_time` siempre — descartada por contradecir el
  contrato acordado (parámetro opcional); reloj implícito en el dominio — vetado por la
  constitución; validar el formato ISO en cada adaptador — descartada por replicar la
  validación, contra FR-009.

## D4 — Alcance del puerto `IncidentRepositoryPort`

- **Decision**: Declarar los cinco métodos acordados: `save_incident`, `get_incident`,
  `find_open_duplicates`, `list_active_incidents` y `check_health`. `SQLiteIncidentRepository`
  los implementa **todos funcionalmente**: `find_open_duplicates` consulta incidentes abiertos
  con la misma `duplicate_group_key` (columna incluida en el esquema nuevo como base de H003) y
  `check_health` ejecuta `SELECT 1`.
- **Rationale**: El puerto es el contrato de la aplicación para los hitos de persistencia (H002
  lectura, H003 escritura, H004 chequeo operativo); declararlo completo ahora evita romper el
  contrato después. La verificación de cumplimiento (`isinstance` con `Protocol`
  `@runtime_checkable`) exige que el adaptador implemente los cinco métodos, por lo que una
  implementación funcional completa es más honesta que `NotImplementedError` y deja H003 con
  base lista sin ampliar el alcance de H002 (el hito sigue siendo de solo lectura: el servicio
  solo invoca `list_active_incidents`).
- **Alternatives considered**: Puerto mínimo con solo `list_active_incidents` — descartada por
  decisión explícita del equipo; métodos H003 como `NotImplementedError` — descartada por ser un
  contrato ficticio.

## D5 — Selección de repositorio por configuración

- **Decision**: `src/adapters/outbound/factory.py` expone `create_repository()` que parsea
  `DATABASE_URL` con el esquema `sqlite:///:memory:` (default) o `sqlite:///<ruta>` y devuelve
  `SQLiteIncidentRepository`. Cualquier otro esquema lanza un error explícito.
- **Rationale**: La constitución (§2) fija la selección del adaptador activo por configuración;
  `sqlite:///:memory:` como default mantiene las pruebas y el smoke test sin archivos en disco y
  sin estado compartido. Un motor nuevo (p. ej. PostgreSQL en H004) exigirá su propio ADR, por
  lo que el factory rechaza esquemas desconocidos en lugar de adivinar.
- **Alternatives considered**: Default a archivo en disco — descartada por acoplar el entorno
  (estado compartido entre ejecuciones); registro de múltiples adaptadores — innecesario hasta
  que exista un segundo motor.

## D6 — Verificación estática de fronteras con Ruff

- **Decision**: Añadir en `pyproject.toml` `[tool.ruff]` (`src = ["src"]`) y `[tool.ruff.lint]`
  (`select = ["E4", "E7", "E9", "F", "TID"]`, `ban-relative-imports = "parents"`). Archivos
  jerárquicos `ruff.toml` con `extend` hacia `pyproject.toml` y `TID251` (`banned-api`) por
  capa: `src/domain/ruff.toml` (banea `fastapi`, `typer`, `sqlite3`, `tiktoken`, `src.adapters`,
  `src.application`), `src/application/ruff.toml` (banea `fastapi`, `typer`, `sqlite3`,
  `tiktoken`, `src.adapters`) y `src/adapters/inbound/ruff.toml` (banea `sqlite3` y los módulos
  concretos de `src.adapters.outbound`, accesibles solo vía `src.adapters.outbound.factory`).
- **Rationale**: Configuración objetivo del skill `hexagonal-architecture` y del Principio IV:
  Ruff es la puerta rápida de estilo e imports prohibidos; `TID252` impide los saltos de
  frontera con imports relativos ascendentes y `TID251` veta los módulos por capa. La prueba
  `ast` de `tests/test_architecture.py` (extendida a outbound) es la verificación semántica
  complementaria.
- **Alternatives considered**: Solo prueba `ast` sin Ruff — descartada: la constitución exige
  ambas verificaciones como complementarias; `flake8` con plugins — vetado por la gobernanza de
  herramientas (Principio III).

## D7 — Estrategia de pruebas BDD

- **Decision**: `tests/test_spec_002_summary.py` mapea 1:1 los cuatro escenarios canónicos del
  spec a funciones `test_bdd_*` (resumen global excluyendo `RESOLVED`, resumen filtrado por
  componente, caso vacío con `200 OK`/JSON de ceros, consulta equivalente por CLI con paridad
  cuerpo a cuerpo), usando `TestClient` y `CliRunner` con fixtures de `tests/conftest.py` y
  almacenamiento `:memory:`. Añade pruebas complementarias: rechazo del filtro vacío
  (`422 problem+json` / exit 1), insensibilidad a mayúsculas del filtro, y verificación de
  cumplimiento de `IncidentRepositoryPort` sobre `SQLiteIncidentRepository` (`isinstance` con
  `Protocol` `@runtime_checkable`).
- **Rationale**: Principio V y skill `bdd-acceptance`: escenarios en lenguaje de negocio antes
  de implementar, adaptadores ejercidos con sus herramientas de prueba (nunca HTTP/CLI real),
  almacenamiento aislado y paridad REST/CLI comparando el mismo JSON. La verificación del puerto
  fue exigida explícitamente por el equipo y protege el contrato estructural del adaptador.
- **Alternatives considered**: Probar contra SQLite en disco — descartada por estado compartido
  entre pruebas; probar el servicio directamente sin adaptadores — insuficiente: la constitución
  exige recorrer los escenarios por cada adaptador primario.

## D8 — Gobernanza documental del cambio

- **Decision**: Al implementar: (1) ADR-001 pasa de **Propuesto** a **Aceptado**, con nota de que
  la optimización aterriza en `src/adapters/outbound/sqlite_repository.py` y el módulo legado
  queda congelado con su deuda documentada; (2) `AGENTS.md` documenta el comando
  `summary` y el endpoint nuevo; (3) `CONTEXT_LOG.md` se re-mide con
  `uv run python -m src.context_audit` y sus tablas de tokens se actualizan.
- **Rationale**: Definition of Done de la constitución (§3): ADR y constitución siguen siendo
  ciertos, y las tablas de tokens son mediciones reales, no estimaciones.
- **Alternatives considered**: Mantener ADR-001 como Propuesto — descartado: el ADR mismo
  condiciona su aplicación a esta tarea (H002); dejarlo Propuesto tras implementarlo haría
  falsos los registros.
