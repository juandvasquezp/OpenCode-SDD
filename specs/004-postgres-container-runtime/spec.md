# Feature Specification: Runtime en contenedores con PostgreSQL y chequeo de salud real (H004)

**Feature Branch**: `004-postgres-container-runtime`

**Created**: 2026-11-24

**Status**: Draft

**Input**: User description: "Necesitamos preparar el servicio para ejecutarse en contenedores
junto con una base de datos relacional dedicada en producción y exponer un chequeo real de salud
de conectividad."

**Hito**: H004 — Persistencia relacional dedicada y runtime en contenedores (`docs/ROADMAP.md`)

**Decisión de respaldo**: ADR-004 — Persistencia dual SQLite/PostgreSQL sin ORM y runtime
multi-contenedor (`docs/adr/004-persistencia-postgresql-y-runtime-contenedores.md`)

## Clarifications

### Session 2026-11-24

- Q: ¿El chequeo de salud es del proceso o de la conectividad real? → A: Conectividad real: el
  chequeo ejecuta una consulta trivial (`SELECT 1`) contra el motor de persistencia activo y solo
  reporta `ok` si esa consulta tiene éxito; que el proceso haya arrancado no basta.
- Q: ¿Qué significa "fallo" para responder con error de servicio? → A: Que el adaptador de
  persistencia reporta no-disponible (`check_health()` retorna falso): la conectividad con el motor
  activo no puede verificarse. Un error de validación de entrada nunca se reporta como fallo de
  salud.
- Q: ¿La suite de pruebas exige un daemon Docker o un PostgreSQL levantado? → A: No: las pruebas
  automatizadas corren sobre SQLite `:memory:` y dobles de prueba; la validación de la
  orquestación es de estructura (`docker compose config`) y la validación en vivo de los
  contenedores es manual.
- Q: ¿Qué pasa con una `DATABASE_URL` inválida o con un esquema desconocido? → A: Fallo explícito
  en el arranque con un mensaje identificable: el sistema nunca adivina el motor; el único default
  documentado es `sqlite:///:memory:` cuando la variable está ausente.
- Q: ¿La CLI `health` comparte el mismo caso de uso que `GET /health`? → A: Sí: ambos adaptadores
  primarios delegan en el mismo caso de uso compartido (`IncidentService`), garantizando paridad
  de comportamiento observable entre web y terminal.
- Q: ¿Qué NO incluye el hito? → A: Migraciones de esquema versionadas, métricas/observabilidad,
  autenticación, TLS y réplicas: quedan fuera de alcance.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Chequeo de salud de conectividad real (Priority: P1)

Como SRE, quiero consultar el estado operativo del servicio y saber si su base de datos responde
de verdad, para confiar en el estado reportado y no en que el proceso simplemente arrancó.

**Why this priority**: Es el requerimiento explícito central del hito: un chequeo que no verifica
la conectividad real da falsa confianza operativa; todo lo demás del hito (contenedores, motor
dedicado) existe para que este chequeo tenga algo real que verificar.

**Independent Test**: Se puede probar por completo levantando el servicio contra su base de datos
configurada, consultando el chequeo (`GET /health` / CLI `health`) y verificando que responde
`{"status": "ok", "database": "connected"}` solo después de ejecutar un `SELECT 1` real contra el
motor activo.

**Acceptance Scenarios**:

1. **Given** el servicio en ejecución con su base de datos dedicada accesible, **When** se
   consulta el chequeo de salud (`GET /health` / CLI `health`), **Then** responde `200 OK` con
   `{"status": "ok", "database": "connected"}` tras ejecutar un `SELECT 1` real sobre la base
   configurada.
2. **Given** el servicio en desarrollo local sin contenedores (motor embebido), **When** se
   consulta el chequeo de salud, **Then** responde `ok` con `database: connected`: el chequeo
   verifica el motor activo, sea embebido o dedicado.

---

### User Story 2 - Señal honesta ante fallo de conectividad (Priority: P1)

Como SRE, quiero que el chequeo de salud reporte error de servicio cuando la base de datos no
responde, para que el orquestador y los humanos reaccionen al fallo real y no a una apariencia de
salud.

**Why this priority**: La señal negativa es la mitad del valor del chequeo: sin ella, un fallo de
conectividad es indistinguible de la salud y el orquestador no puede actuar. Junto con la User
Story 1 forma el contrato completo del chequeo.

**Independent Test**: Se puede probar por completo con un adaptador de persistencia que reporta
no-disponible (`check_health()` falso), verificando que `GET /health` responde `503 Service
Unavailable` con `{"status": "error", "database": "unavailable"}` y que la CLI `health` termina con
código de salida 1.

**Acceptance Scenarios**:

1. **Given** el servicio en ejecución y un adaptador de persistencia que reporta no-disponible,
   **When** se consulta el chequeo por HTTP (`GET /health`), **Then** responde `503 Service
   Unavailable` con `{"status": "error", "database": "unavailable"}`.
2. **Given** el servicio en ejecución y un adaptador de persistencia que reporta no-disponible,
   **When** se consulta el chequeo desde la terminal (CLI `health`), **Then** el comando termina
   con código de salida 1 y reporta la base de datos como no disponible.

---

### User Story 3 - Selección transparente del motor de persistencia (Priority: P2)

Como responsable de plataforma, quiero elegir el motor de persistencia (SQLite o PostgreSQL) solo
con la configuración, para correr desarrollo local y pruebas rápidas sin contenedores y el runtime
de producción con base dedicada, sin cambiar el código.

**Why this priority**: La selección por configuración es lo que hace que el resto del hito sea
transparente: sin ella, cada entorno exigiría código distinto. Va después del chequeo porque este
existe para verificar el motor que esta historia selecciona.

**Independent Test**: Se puede probar por completo arrancando el servicio con distintos valores de
`DATABASE_URL` y verificando qué adaptador de persistencia queda activo: `postgresql://` activa el
adaptador PostgreSQL, `sqlite:///` (o la variable ausente) activa SQLite con default
`:memory:`.

**Acceptance Scenarios**:

1. **Given** una `DATABASE_URL` con esquema `postgresql://` (p. ej. apuntando a la base dedicada),
   **When** el servicio arranca, **Then** el adaptador de persistencia activo es PostgreSQL y el
   chequeo de salud verifica ese motor.
2. **Given** una `DATABASE_URL` con esquema `sqlite:///` o la variable ausente, **When** el
   servicio arranca, **Then** el adaptador de persistencia activo es SQLite (default
   `sqlite:///:memory:`) y el desarrollo local y las pruebas rápidas corren sin contenedores ni
   servicios externos.
3. **Given** una `DATABASE_URL` con un esquema desconocido o una URL inválida, **When** el servicio
   arranca, **Then** falla de forma explícita con un mensaje identificable: nunca adivina el
   motor ni degrada silenciosamente a otro.

---

### User Story 4 - Paridad del chequeo entre web y terminal (Priority: P2)

Como usuaria de IncidentOps, quiero el mismo chequeo de salud desde la API HTTP y desde la CLI,
para confiar en que ambas interfaces reflejan la misma realidad operativa del servicio.

**Why this priority**: La paridad es un principio del producto: ambas interfaces comparten el
mismo caso de uso y solo cambia la presentación. Va después de las historias de chequeo y selección
porque hereda su contrato.

**Independent Test**: Se puede probar por completo consultando el chequeo por ambas interfaces
sobre el mismo almacén, primero accesible y luego no-disponible, y comparando las respuestas
campo por campo (solo cambian el código HTTP frente al código de salida).

**Acceptance Scenarios**:

1. **Given** el servicio con su base de datos accesible, **When** se consulta el chequeo por HTTP
   (`GET /health`) y por CLI (`health`), **Then** ambas interfaces confirman la misma conectividad
   con el mismo contrato JSON (`status` y `database` idénticos).
2. **Given** el servicio con un adaptador de persistencia no-disponible, **When** se consulta el
   chequeo por ambas interfaces, **Then** ambas reportan la base de datos como no disponible:
   `503 Service Unavailable` en HTTP y código de salida 1 en CLI.

---

### User Story 5 - Orquestación reproducible en dos contenedores (Priority: P3)

Como responsable de plataforma, quiero levantar el servicio completo (API + base de datos
dedicada) con un solo comando de orquestación, para desplegar y reproducir el mismo entorno en
cualquier máquina con Docker.

**Why this priority**: La orquestación materializa la topología de ADR-004, pero es la capa más
externa: las historias anteriores (chequeo, selección de motor, paridad) entregan valor también en
desarrollo local sin contenedores. Este hito no exige que la suite automatizada levante
contenedores.

**Independent Test**: Se puede probar por completo validando la estructura de la orquestación sin
daemon (`docker compose config`) y, con Docker disponible, levantándola y verificando que el
servicio `api` arranca solo después de que `db` está sano y que su healthcheck confirma la
conectividad.

**Acceptance Scenarios**:

1. **Given** el repositorio con su imagen de contenedor construida sobre `python:3.12-slim` con
   `uv` y un `.dockerignore` limpio, **When** se construye la imagen, **Then** el build es
   reproducible con las dependencias declaradas y sin artefactos locales innecesarios.
2. **Given** la orquestación de dos servicios (`api` y `db`), **When** se levanta, **Then** el
   servicio `api` espera a que `db` pase su healthcheck (`pg_isready`) antes de arrancar
   (`depends_on` con `service_healthy`).
3. **Given** la orquestación levantada con `DATABASE_URL` del servicio `api` apuntando al servicio
   `db`, **When** se consulta el healthcheck del servicio `api` sobre `/health`, **Then** confirma
   conectividad real contra la base dedicada (`SELECT 1`).
4. **Given** la orquestación con volumen persistente en `db`, **When** los contenedores se
   reinician, **Then** los datos de la base dedicada sobreviven al reinicio.
5. **Given** un entorno sin daemon Docker, **When** se valida la estructura de la orquestación
   (`docker compose config`), **Then** la configuración es válida: la validación estructural no
   exige contenedores levantados.

---

### Edge Cases

- ¿Qué pasa si `DATABASE_URL` está ausente? Se usa el default documentado `sqlite:///:memory:`:
  desarrollo local y pruebas rápidas sin contenedores.
- ¿Qué pasa si `DATABASE_URL` tiene un esquema desconocido o es inválida? Fallo explícito en el
  arranque con un mensaje identificable; nunca se adivina el motor ni se degrada a otro.
- ¿Un error de validación de entrada se reporta como fallo de salud? No: el chequeo de salud no
  recibe entradas de negocio; los errores de validación siguen su contrato vigente (`422` /
  código de salida 1) y nunca producen un `503`.
- ¿El chequeo de salud cachea su resultado? No: cada consulta ejecuta la verificación en vivo
  (`SELECT 1`); una base que cae después del arranque produce `503` en la siguiente consulta.
- ¿El chequeo de salud verifica la base o el resto de las capacidades? Solo la conectividad del
  motor activo: no valida datos, no clasifica incidentes ni comprueba otros servicios.
- ¿La suite automatizada falla sin Docker o PostgreSQL? No: corre sobre SQLite `:memory:` y dobles
  de prueba; la validación estructural (`docker compose config`) y la validación en vivo de
  contenedores son fases separadas y esta última es manual.
- ¿El healthcheck del servicio `db` es el mismo que el del servicio `api`? No: `db` usa su propia
  sonda de disponibilidad del motor (`pg_isready`); `api` expone el chequeo de conectividad real
  sobre `/health`.
- ¿Reiniciar los contenedores pierde los incidentes? No: el volumen persistente del servicio `db`
  conserva los datos entre reinicios.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: El sistema MUST exponer un chequeo de salud de conectividad real por API HTTP
  (`GET /health`) y por CLI (comando `health`) que ejecuta una consulta trivial (`SELECT 1`)
  sobre la base de datos configurada y, cuando tiene éxito, responde `200 OK` con
  `{"status": "ok", "database": "connected"}`.
- **FR-002**: Cuando el adaptador de persistencia activo reporta no-disponible (`check_health()`
  retorna falso), el chequeo de salud MUST responder `503 Service Unavailable` con
  `{"status": "error", "database": "unavailable"}` por HTTP y terminar con código de salida 1 por
  CLI; el fallo reportado es de conectividad, nunca un error de validación de entrada.
- **FR-003**: El adaptador de persistencia activo MUST seleccionarse exclusivamente por la
  configuración (`DATABASE_URL`): el esquema `postgresql://` activa el adaptador PostgreSQL; el
  esquema `sqlite:///` o la variable ausente activa SQLite con default `sqlite:///:memory:`.
- **FR-004**: Una `DATABASE_URL` con esquema desconocido o inválida MUST producir un fallo
  explícito en el arranque con un mensaje identificable: el sistema nunca adivina el motor ni
  degrada silenciosamente a otro.
- **FR-005**: El chequeo de salud MUST ejecutar la verificación en vivo en cada consulta: sin
  caché de resultados; un fallo de conectividad posterior al arranque se refleja en la siguiente
  consulta.
- **FR-006**: Ambos adaptadores primarios (HTTP y CLI) MUST delegar el chequeo de salud en el
  mismo caso de uso compartido (`IncidentService`): mismo comportamiento observable, solo cambian
  serialización y código de salida; ninguna interfaz replica lógica de negocio.
- **FR-007**: El repositorio MUST incluir una imagen de contenedor reproducible (`Dockerfile`
  basado en `python:3.12-slim` con `uv` como gestor de entorno y un `.dockerignore` que excluye
  artefactos locales innecesarios).
- **FR-008**: El repositorio MUST incluir una orquestación de dos servicios (`docker-compose.yml`):
  un servicio `db` (`postgres:16-alpine` con volumen persistente y healthcheck `pg_isready`) y un
  servicio `api` (con `DATABASE_URL` apuntando al servicio `db`, `depends_on` con condición
  `service_healthy` y healthcheck sobre `/health`).

### Requisitos No Funcionales (RNF)

- **RNF-001**: Reproducibilidad del build de contenedores — la imagen MUST construirse de forma
  determinista a partir de las dependencias declaradas en el manifiesto del proyecto (resueltas
  por `uv`), y la estructura de la orquestación MUST validarse sin daemon (`docker compose
  config`).
- **RNF-002**: Aislamiento de pruebas del daemon — la suite automatizada MUST pasar en un entorno
  sin daemon Docker y sin PostgreSQL levantado: las pruebas usan SQLite `:memory:` y dobles de
  prueba para el adaptador de persistencia; ninguna prueba automatizada exige contenedores.
- **RNF-003**: Paridad de adaptadores de salida — los adaptadores SQLite y PostgreSQL MUST
  mantener el mismo esquema, consultas semánticamente equivalentes y la misma semántica de
  errores; solo cambia el marcador según el driver (`?` en SQLite, `%s` en PostgreSQL) y los
  timestamps se serializan en ISO 8601 sobre columnas `TEXT` en ambos motores.
- **RNF-004**: Aislamiento de dependencias — el driver PostgreSQL (`psycopg[binary]`, sin ORM)
  vive exclusivamente en la capa de adaptadores de salida, oculto tras el puerto de persistencia;
  dominio y aplicación no conocen el motor activo y la verificación estática de fronteras
  (`ruff` + prueba de arquitectura) sigue en verde.

### Key Entities *(include if feature involves data)*

- **Chequeo de salud**: verificación en vivo de la conectividad con el motor de persistencia
  activo, expresada como estado operativo (`ok` / `error`) y estado de la base de datos
  (`connected` / `unavailable`); no valida datos ni clasifica incidentes.
- **Configuración de persistencia**: URL de conexión (`DATABASE_URL`) que determina el motor
  activo (SQLite para desarrollo local y pruebas; PostgreSQL para el runtime de producción en
  contenedores); su ausencia tiene el default documentado `sqlite:///:memory:` y un esquema
  desconocido es un error explícito.
- **Topología de runtime**: orquestación de dos servicios — `api` (el servicio de IncidentOps con
  sus interfaces web y de terminal) y `db` (la base relacional dedicada con volumen persistente y
  sonda propia de disponibilidad) — donde `api` depende de la salud de `db` para arrancar.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: El 100 % de las consultas de salud con conectividad disponible responde `ok` con
  `database: connected`, verificadas por una consulta real (`SELECT 1`) contra el motor activo.
- **SC-002**: El 100 % de las consultas de salud con el motor inaccesible responde error de
  servicio (`503` por HTTP / código de salida 1 por CLI): cero falsos positivos de salud.
- **SC-003**: La suite completa de pruebas pasa en el 100 % de las ejecuciones en un entorno sin
  daemon Docker y sin PostgreSQL levantado.
- **SC-004**: Un responsable de plataforma levanta el entorno completo (API + base dedicada) con
  un solo comando de orquestación y el servicio queda operativo en menos de 2 minutos.
- **SC-005**: El 100 % de los arranques con la misma `DATABASE_URL` selecciona el mismo motor de
  persistencia, y el 100 % de los arranques con esquema desconocido falla de forma explícita.

## Assumptions

- ADR-004 (Propuesto) respalda esta feature: persistencia dual SQLite/PostgreSQL sin ORM, driver
  `psycopg[binary]` con SQL parametrizado, selección por `DATABASE_URL` y topología de dos
  contenedores. La constitución (v1.1.0) ya incorpora la enmienda del Principio III que habilita
  el motor nuevo.
- El default documentado de `DATABASE_URL` es `sqlite:///:memory:`; el desarrollo local y las
  pruebas rápidas no exigen contenedores ni servicios externos.
- El chequeo de salud verifica solo la conectividad del motor activo: no es un diagnóstico de
  datos, ni de otros servicios, ni incluye métricas.
- La validación de contenedores tiene dos fases: estructural (`docker compose config`, sin daemon)
  y en vivo (levantar la orquestación, manual); la suite automatizada solo cubre la primera y las
  pruebas de comportamiento corren sobre SQLite `:memory:` y dobles de prueba.
- Los healthchecks de la orquestación son los indicados por ADR-004: `pg_isready` para el servicio
  `db` y el chequeo de conectividad real sobre `/health` para el servicio `api`.
- La paridad de adaptadores de salida (mismo esquema, consultas equivalentes, misma semántica de
  errores, timestamps ISO 8601 en `TEXT`) es una restricción permanente heredada de ADR-004 y la
  constitución, no una meta puntual de este hito.
- Fuera de alcance: migraciones de esquema versionadas, métricas/observabilidad, autenticación,
  TLS, réplicas y despliegue en proveedor de nube.
