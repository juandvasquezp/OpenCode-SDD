# Bitácora de Desarrollo Guiado por Especificaciones — Semana 2 (`SDD_LOG.md`)

**Estudiante(s)**: `Juan David Vásquez Pinzón`
**Fecha**: `2026-11-24`
**Modelos Utilizados en OpenCode (Plan/Razonamiento vs. Build/Implementación)**: `GLM 5.3
(huawei-maas) operando como arnés: orquesta los comandos /speckit.* y delega cada fase a
subagentes; un único modelo cubrió Plan/Razonamiento (clarify, plan, analyze) y
Build/Implementación (implement), con verificación determinista (ruff + pytest) entre fases`

---

## 1. Elicitación con `/speckit.clarify` y Auditoría con `/speckit.analyze`

### 1.1 Feature `003-incident-lifecycle-sla`

- **Ambigüedades y casos borde detectados con `/speckit.clarify`**:
  1. **Campos obligatorios vs. opcionales en la creación**: se aclaró que `title` y `raw_text`
     son obligatorios (vacíos o solo espacios → `422` / exit 1) y que `incident_id`
     (autogenerado `INC-<HEX8>`), `created_at` (instante actual) y `status` (default `OPEN`)
     son opcionales — sin esa frontera, la validación de la creación quedaba indefinida.
  2. **Criterio exacto de duplicado abierto**: la coincidencia es por `duplicate_group_key`
     únicamente en estados abiertos (`OPEN`, `IN_PROGRESS`, `ESCALATION_REQUIRED`),
     excluyendo `RESOLVED` y el propio identificador recién creado; `duplicate_of` lista
     todos los equivalentes del más antiguo al más reciente (orden determinista).
  3. **Semántica de error de la auditoría de SLA**: `404` para id inexistente vs. `422` para
     `reference_time < created_at` son errores distintos con códigos distintos; nunca
     minutos negativos ni evaluación parcial.
  4. **Ciclo de vida sin transiciones**: el hito no incluye comandos de transición de estado;
     el estado se fija en la creación y el ciclo de vida se consulta (`show`), no se
     transiciona — esto evitó implementar una máquina de estados fuera de alcance.
  5. **Conflicto de identificador**: crear con `incident_id` existente es `409 Conflict`
     (nunca sobrescribe) y el aviso de duplicado es informativo (crea y advierte, no
     bloquea).
- **Hallazgos o validaciones de `/speckit.analyze` antes de implementar**: la auditoría
  confirmó cobertura 1:1 entre los escenarios BDD del `spec.md` y las tareas del `tasks.md`
  (sin requisitos huérfanos ni tareas sin mapeo), que el plan respetaba la constitución
  (validación concentrada en `IncidentService`, repositorio inyectado por puerto, dominio
  intacto) y que los contratos HTTP/CLI quedaban en paridad (misma salida JSON, solo cambia
  serialización y código de salida). Los casos borde (estado inválido, reporte sin regla de
  triaje, creación directa como `RESOLVED`) quedaron como escenarios de primera clase en el
  spec antes de escribir código.

### 1.2 Feature `004-postgres-container-runtime`

- **Ambigüedades y RNF aclarados antes de diseñar PostgreSQL/Compose**:
  1. **¿El chequeo de salud es del proceso o de la conectividad?** → Conectividad real: un
     `SELECT 1` contra el motor activo en cada consulta, sin caché (un `200` refleja que la
     base responde, no solo que el proceso arrancó).
  2. **¿Qué significa "fallo" para el `503`?** → El adaptador de persistencia reporta
     no-disponible (`check_health()` falso); nunca es un error de validación de entrada
     (esos siguen siendo `422`).
  3. **¿La suite exige daemon Docker o PostgreSQL levantado?** → No: RNF de aislamiento —
     las pruebas corren sobre SQLite `:memory:` y dobles de prueba; la validación de
     contenedores es estructural (`docker compose config`) y la validación en vivo es
     manual. Esto mantiene `uv run pytest` rápido y reproducible sin servicios externos.
  4. **¿`DATABASE_URL` con esquema desconocido?** → Fallo explícito con la URL en el
     mensaje; el sistema nunca adivina el motor.
  5. **RNF de paridad de adaptadores de salida**: SQLite y PostgreSQL mantienen mismo
     esquema, consultas semánticamente equivalentes y timestamps ISO 8601 en `TEXT`
     (ADR-004), con `psycopg` confinado a `src/adapters/outbound/` tras el puerto.
- **Hallazgo crítico de `/speckit.analyze`**: la auditoría detectó que la prueba de
  arquitectura (`ast`) y el `ruff.toml` jerárquico **rechazarían `psycopg` en
  `src/adapters/outbound/`** (solo admitían stdlib), lo que habría roto RNF-004 al
  implementar. Se resolvió en diseño (research D8 + tareas T005/T006): recalibrar ambas
  puertas para autorizar el driver exclusivamente en outbound y vetarlo en dominio,
  aplicación e inbound — sin relajar ninguna restricción vigente. También se retiraron
  marcas `[P]` de tareas de pruebas que compartían archivo (inconsistencia con la
  definición de paralelismo del template).

---

## 2. Comparación Crítica: SDD Manual (Iteración 1) vs. GitHub Spec Kit (Iteración 2 y Retos)

| Dimensión Comparada | SDD Manual (Iteración 1: `001`) | GitHub Spec Kit (Iteración 2 y Retos: `002`–`004`) |
| :--- | :--- | :--- |
| **Separación *QUÉ* vs. *CÓMO* vs. *TAREAS*** | Un único `spec.md` manual mezclaba qué, contratos y hasta detalles de implementación; el "cómo" vivía implícito en la conversación con el modelo. | Tres artefactos con responsabilidades disjuntas: `spec.md` (QUÉ: historias, escenarios BDD, FR/RNF), `plan.md` (CÓMO: decisiones técnicas, estructura) y `tasks.md` (TAREAS: checklist ejecutable). La separación hace auditable que ninguna tarea invente comportamiento no especificado. |
| **Gestión de ambigüedades (`/speckit.clarify`)** | Se resolvían en el chat, sin registro: la decisión quedaba enterrada en la conversación y era irreproducible. | Sesión de clarificación **persistida** en la sección `Clarifications` del spec (Q/A fechados): las ambigüedades de duplicados, SLA y runtime quedaron documentadas antes de planificar y son parte del artefacto que se audita. |
| **Consistencia contra la Constitución (`/speckit.analyze`)** | Verificación informal: releer el spec y confiar en el modelo. | Auditoría estructurada con reporte tabulado (inconsistencias, sub-especificación, cobertura spec↔tasks, alineación constitucional). En H004 detectó un riesgo real (las puertas `ast`/Ruff vetaban `psycopg`) **antes** de escribir código. |
| **Riesgo de verbosidad / exceso de Markdown** | Bajo (un solo archivo), pero al costo de perder trazabilidad. | Alto por diseño (spec + plan + tasks + research + data-model + contracts + checklists por feature). Se mitigó con curaduría: checklists finitos, `tasks.md` conciso y la constitución como filtro que rechaza prosa sin función. |

- **Análisis basado en MartinFowler.com (Birgitta Böckeler)**:
  1. **Nivel de madurez**: ubico este proyecto en **Spec-anchored**. La especificación precede
     y gatea la implementación (nadie escribe código sin escenarios BDD aprobados), pero la
     fuente de verdad ejecutable son las pruebas `test_bdd_*` que anclan cada escenario 1:1,
     y el código sigue siendo el artefacto vivo: el spec no se genera desde el código ni el
     código se genera ciegamente desde el spec. No es *Spec-first* puro porque el flujo no
     termina en la spec (Spec Kit la conecta con plan/tasks/implement), y no es
     *Spec-as-source* porque las specs se curan a mano con `clarify`, no se sintetizan.
  2. **Contra las "montañas de Markdown"**: las técnicas aplicadas fueron: (a) `docs/ROADMAP.md`
     deliberadamente corto (una tabla de hitos y un párrafo "listo cuando" por hito, nada
     más); (b) curaduría en `clarify` — solo se documentan Q/A que cambian una decisión, no
     toda la conversación; (c) `tasks.md` con desglose conciso y verificable (27 tareas para
     H004, cada una con ruta exacta), nunca prosa narrativa; (d) verificación determinista:
     `uv run pytest -v` y `uv run ruff check src/` como jueces finales, de modo que aprobar
     una spec nunca es un acto de fe sobre Markdown sino una compuerta ejecutable; y (e)
     `/speckit.analyze` como lector automático de consistencia, para no re-leer montañas a
     mano buscando desincronizaciones.

---

## 3. *Commands* vs. *Agent Skills*, Arquitectura Hexagonal, ADRs y Uso de *Reasoning*

- **Diferencia entre *Commands* (`/speckit.*`) y *Agent Skills***: los *commands* son prompts
  explícitos que el operador invoca por nombre (`.opencode/commands/speckit.*.md`): definen
  **flujos de trabajo** con pasos, scripts y compuertas. Las *skills* (`.opencode/skills/*/SKILL.md`)
  se **cargan bajo demanda**: OpenCode las inyecta cuando la descripción del frontmatter
  coincide con la tarea en curso (carga progresiva), sin que nadie las invoque
  explícitamente — el agente que redacta un ADR "descubre" el estándar `adr-writer` porque su
  descripción matchea, igual que `hexagonal-architecture` matchea cualquier cambio en `src/`.
  El orden causal **ADR → Constitución → Hito** fue necesario en ambos casos porque la
  constitución es normativa y prevalece: en clase, ADR-003 se ratificó en la constitución
  antes de migrar a hexagonal; en el Reto 2, especificar H004 contra la constitución v1.0.0
  habría producido una spec **no implementable** (el Principio III vetaba cualquier driver
  externo). ADR-004 consume la cláusula "hasta emitir un ADR específico para otro motor", la
  constitución pasa a v1.1.0 en el mismo cambio (con `pyproject.toml` y `AGENTS.md`, como
  exige la regla de enmienda), y solo entonces la feature 004 puede especificarse con
  respaldo normativo.
- **Valor de la Arquitectura Hexagonal**: compartir `IncidentService` e
  `IncidentRepositoryPort` hizo que H004 fuera un cambio **aditivo y confinado**: el
  adaptador PostgreSQL (`PostgresIncidentRepository`) implementa el puerto ya existente, la
  fábrica gana un esquema (`postgresql://`), y `GET /health` + CLI `health` son traducciones
  finas del mismo caso de uso `check_health()`. El dominio (`src/domain/`) no se tocó en
  absoluto — ni una línea — y la aplicación solo ganó un método que delega en el puerto.
  Las compuertas lo prueban: `ruff check` y `tests/test_architecture.py` (recalibradas para
  admitir `psycopg` solo en outbound) siguen en verde. Un futuro adaptador MCP o un motor
  distinto se incorporan igual: implementando el puerto y añadiendo una rama de fábrica.
- **Uso intencional de *Reasoning / Extended Thinking***: el razonamiento extendido aporta
  más valor donde el problema es **ambiguo y caro de revertir**: en `/speckit.clarify`
  (decidir qué se promete y qué no: duplicados, semántica de errores, alcance del hito) y en
  `/speckit.analyze` (detectar la contradicción entre la constitución y el driver nuevo
  exige razonar sobre normas, no sobre sintaxis). En `/speckit.plan` el valor es medio: las
  decisiones técnicas ya están restringidas por ADR-004 y la constitución. En
  `/speckit.implement`, en cambio, un modelo rápido es más eficiente: el trabajo es
  mecánico y verificable, y la corrección no la da el razonamiento del modelo sino las
  compuertas deterministas (`ruff`, `pytest`, `docker compose config`) que fallan ruidosamente.

---

## 4. Evidencia de Verificación Determinista

- **Análisis estático de fronteras hexagonales (`uv run ruff check src/`)**:

```text
All checks passed!
```

- **Salida completa de `uv run pytest -v`**:

```text
============================= test session starts ==============================
platform linux -- Python 3.14.10, pytest-9.2.0, pluggy-1.7.0 -- /home/juan-david/Code/2026-II/ISIA/starter-project/.venv/bin/python
cachedir: .pytest_cache
rootdir: /home/juan-david/Code/2026-II/ISIA/starter-project
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.16.0
collecting ... collected 64 items

tests/test_architecture.py::test_domain_no_importa_frameworks_ni_adaptadores PASSED [  1%]
tests/test_architecture.py::test_application_solo_depende_del_dominio_y_de_la_stdlib PASSED [  3%]
tests/test_architecture.py::test_outbound_solo_stdlib_dominio_y_aplicacion PASSED [  4%]
tests/test_architecture.py::test_inbound_no_importa_repositorios_concretos PASSED [  6%]
tests/test_domain_regression.py::test_casos_canonicos_conservan_su_clasificacion[INC-1001-expected0] PASSED [  7%]
tests/test_domain_regression.py::test_casos_canonicos_conservan_su_clasificacion[INC-1002-expected1] PASSED [  9%]
tests/test_domain_regression.py::test_casos_canonicos_conservan_su_clasificacion[INC-1003-expected2] PASSED [ 10%]
tests/test_domain_regression.py::test_casos_canonicos_conservan_su_clasificacion[INC-1004-expected3] PASSED [ 12%]
tests/test_domain_regression.py::test_casos_canonicos_conservan_su_clasificacion[INC-1005-expected4] PASSED [ 14%]
tests/test_domain_regression.py::test_casos_canonicos_conservan_su_clasificacion[INC-1006-expected5] PASSED [ 15%]
tests/test_domain_regression.py::test_casos_canonicos_conservan_su_clasificacion[INC-1007-expected6] PASSED [ 17%]
tests/test_domain_regression.py::test_casos_canonicos_conservan_su_clasificacion[INC-1008-expected7] PASSED [ 18%]
tests/test_domain_regression.py::test_casos_canonicos_conservan_su_clasificacion[INC-1009-expected8] PASSED [ 20%]
tests/test_domain_regression.py::test_casos_canonicos_conservan_su_clasificacion[INC-1010-expected9] PASSED [ 21%]
tests/test_spec_001_triage.py::test_escenario_1_caida_critica_de_pagos_por_http PASSED [ 23%]
tests/test_spec_001_triage.py::test_escenario_2_cuenta_individual_bloqueada PASSED [ 25%]
tests/test_spec_001_triage.py::test_escenario_3_entradas_vacias_por_http[payload0-raw_text] PASSED [ 26%]
tests/test_spec_001_triage.py::test_escenario_3_entradas_vacias_por_http[payload1-incident_id] PASSED [ 28%]
tests/test_spec_001_triage.py::test_http_json_malformado_responde_400_problem_json PASSED [ 29%]
tests/test_spec_001_triage.py::test_http_campo_faltante_responde_422_problem_json PASSED [ 31%]
tests/test_spec_001_triage.py::test_escenario_4_paridad_de_la_cli PASSED [ 32%]
tests/test_spec_001_triage.py::test_escenario_5_entradas_vacias_por_cli[args0-raw_text] PASSED [ 34%]
tests/test_spec_001_triage.py::test_escenario_5_entradas_vacias_por_cli[args1-incident_id] PASSED [ 35%]
tests/test_spec_001_triage.py::test_escenario_6_contrato_completo_y_operacion_stateless PASSED [ 37%]
tests/test_spec_002_summary.py::test_sqlite_repository_cumple_incident_repository_port PASSED [ 39%]
tests/test_spec_002_summary.py::test_bdd_resumen_global_excluyendo_resueltos PASSED [ 40%]
tests/test_spec_002_summary.py::test_bdd_caso_vacio_responde_con_ceros PASSED [ 42%]
tests/test_spec_002_summary.py::test_bdd_escalamiento_preventivo_al_75_por_ciento PASSED [ 43%]
tests/test_spec_002_summary.py::test_bdd_incumplimiento_estricto PASSED  [ 45%]
tests/test_spec_002_summary.py::test_bdd_minutos_por_cobertura_y_orden PASSED [ 46%]
tests/test_spec_002_summary.py::test_bdd_resumen_filtrado_por_componente PASSED [ 48%]
tests/test_spec_002_summary.py::test_bdd_filtro_insensible_y_validacion PASSED [ 50%]
tests/test_spec_002_summary.py::test_bdd_consulta_equivalente_por_cli PASSED [ 51%]
tests/test_spec_002_summary.py::test_cli_errores_y_formato PASSED        [ 53%]
tests/test_spec_002_summary.py::test_rendimiento_resumen_10_mil_incidentes PASSED [ 54%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_creacion_inicial_sin_duplicados_previos PASSED [ 56%]
tests/test_spec_003_lifecycle_sla.py::test_creacion_rechaza_titulo_y_texto_vacios PASSED [ 57%]
tests/test_spec_003_lifecycle_sla.py::test_creacion_sin_identificador_lo_autogenera PASSED [ 59%]
tests/test_spec_003_lifecycle_sla.py::test_creacion_con_identificador_existente_rechaza_conflicto PASSED [ 60%]
tests/test_spec_003_lifecycle_sla.py::test_creacion_con_estado_invalido_rechaza_422 PASSED [ 62%]
tests/test_spec_003_lifecycle_sla.py::test_creacion_sin_regla_de_triaje_es_error_explicito PASSED [ 64%]
tests/test_spec_003_lifecycle_sla.py::test_creacion_durable_entre_sesiones PASSED [ 65%]
tests/test_spec_003_lifecycle_sla.py::test_creacion_directa_como_resuelto PASSED [ 67%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_deteccion_de_duplicado_abierto PASSED [ 68%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_duplicado_resuelto_no_genera_aviso PASSED [ 70%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_duplicado_ordenado_del_mas_antiguo PASSED [ 71%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_auditoria_determinista_horario_habil PASSED [ 73%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_auditoria_posterior_al_vencimiento PASSED [ 75%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_auditoria_id_inexistente PASSED [ 76%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_auditoria_referencia_anterior_a_creacion PASSED [ 78%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_operacion_equivalente_cli PASSED [ 79%]
tests/test_spec_003_lifecycle_sla.py::test_cli_errores_y_formato PASSED  [ 81%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_consulta_ciclo_de_vida PASSED [ 82%]
tests/test_spec_004_runtime_health.py::test_bdd_chequeo_salud_ok_sqlite_memory PASSED [ 84%]
tests/test_spec_004_runtime_health.py::test_bdd_cli_health_ok PASSED     [ 85%]
tests/test_spec_004_runtime_health.py::test_bdd_health_no_disponible_503 PASSED [ 87%]
tests/test_spec_004_runtime_health.py::test_bdd_cli_health_fallo_exit_1 PASSED [ 89%]
tests/test_spec_004_runtime_health.py::test_bdd_chequeo_en_vivo_sin_cache PASSED [ 90%]
tests/test_spec_004_runtime_health.py::test_bdd_seleccion_de_motor_por_database_url PASSED [ 92%]
tests/test_spec_004_runtime_health.py::test_repositories_cumplen_puerto_sin_servidor PASSED [ 93%]
tests/test_spec_004_runtime_health.py::test_bdd_paridad_chequeo_web_terminal PASSED [ 95%]
tests/test_spec_004_runtime_health.py::test_bdd_imagen_reproducible_python_slim_con_uv PASSED [ 96%]
tests/test_spec_004_runtime_health.py::test_bdd_dockerignore_excluye_artefactos_locales PASSED [ 98%]
tests/test_spec_004_runtime_health.py::test_bdd_orquestacion_dos_servicios_con_healthchecks PASSED [100%]

=============================== warnings summary ===============================
.venv/lib/python3.14/site-packages/fastapi/testclient.py:1
  /home/juan-david/Code/2026-II/ISIA/starter-project/.venv/lib/python3.14/site-packages/fastapi/testclient.py:1: StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.
    from starlette.testclient import TestClient as TestClient  # noqa

-- Docs: https://docs.pytest.org/en/stable/capture-warnings.html
======================== 64 passed, 1 warning in 1.20s =========================
```

- **Evidencia de CLI Typer y containerización (`docker compose config` / `docker compose up --build`)**:

CLI `triage` (exit 0):

```text
{"incident_id": "INC-1001", "severity": "P0", "component": "payments-gateway", "recommended_team": "Backend-Core", "duplicate_group_key": "payments-gateway:http-502-outage", "rationale": "P0 por caída total del flujo crítico de cobros con error HTTP 502 en payments-gateway que bloquea las transacciones de los clientes.", "consistency_ratio": 1.0}
exit=0
```

CLI `health` (exit 0):

```text
{"status": "ok", "database": "connected"}
exit=0
```

`docker compose config -q` (estructura válida; extracto de `docker compose config`):

```text
services:
  api:
    environment:
      DATABASE_URL: postgresql://incidentops:incidentops@db:5432/incidentops
    depends_on:
      db:
        condition: service_healthy
        required: true
    healthcheck:
      test:
        - CMD-SHELL
        - python -c "import sys, urllib.request as u; sys.exit(0 if u.urlopen('http://127.0.0.1:8000/health').status == 200 else 1)"
    ports:
      - mode: ingress
        target: 8000
        published: "8000"
  db:
    environment:
      POSTGRES_DB: incidentops
      POSTGRES_PASSWORD: incidentops
      POSTGRES_USER: incidentops
    image: postgres:16-alpine
    volumes:
      - type: volume
        source: incidentops_pgdata
        target: /var/lib/postgresql/data
    healthcheck:
      test:
        - CMD-SHELL
        - pg_isready -U $$POSTGRES_USER -d $$POSTGRES_DB
```

`docker compose up --build -d` (build con `uv sync --frozen --no-dev` sobre
`python:3.12-slim`, `psycopg 3.3.9` instalado; ambos servicios healthy):

```text
 Container starter-project-db-1   Healthy
 Container starter-project-api-1  Started
NAME                    IMAGE                 STATUS                    PORTS
starter-project-api-1   starter-project-api   Up 41 seconds (healthy)   0.0.0.0:8000->8000/tcp
starter-project-db-1    postgres:16-alpine    Up 46 seconds (healthy)    5432/tcp
```

Chequeo real contra PostgreSQL en el contenedor (`SELECT 1` vía `GET /health`) y creación
end-to-end persistida en PostgreSQL:

```text
$ curl -s -w '\nHTTP %{http_code}\n' http://localhost:8000/health
{"status":"ok","database":"connected"}
HTTP 200

$ curl -s -X POST http://localhost:8000/api/v1/incidents -H 'Content-Type: application/json' \
    -d '{"title":"Caída total del gateway de pagos","raw_text":"El gateway de pagos devuelve HTTP 502 en todas las transacciones, caída total del servicio"}'
{"incident_id":"INC-D7978E9E","title":"Caída total del gateway de pagos","component":"payments-gateway","severity":"P0","status":"OPEN","recommended_team":"Backend-Core","duplicate_group_key":"payments-gateway:http-502-outage","rationale":"P0 por caída total del flujo crítico de cobros con error HTTP 502 en payments-gateway que bloquea las transacciones de los clientes.","consistency_ratio":1.0,"created_at":"2026-11-24T19:00:22.953591","is_duplicate":false,"duplicate_of":[]}
HTTP 201
```
