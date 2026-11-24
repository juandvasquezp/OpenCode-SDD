# Feature Specification: Ciclo de vida, duplicados y auditoría de SLA (H003)

**Feature Branch**: `003-incident-lifecycle-sla`

**Created**: 2026-11-24

**Status**: Draft

**Input**: User description: "Necesitamos guardar los incidentes cuando llegan, avisar si ya
había otro equivalente abierto, y consultar cómo va su SLA tanto por API como desde nuestra
herramienta CLI."

**Hito**: H003 — Ciclo de vida, duplicados y SLA (`docs/ROADMAP.md`)

## Clarifications

### Session 2026-11-24

- Q: ¿Qué campos exige la creación y cuáles son opcionales? → A: Obligatorios `title` y
  `raw_text` (vacíos o solo espacios → `422 Unprocessable Entity` en API / código de salida 1 en
  CLI); opcionales `incident_id` (autogenerado `INC-<HEX8>` si se omite), `created_at` (instante
  actual si se omite) y `status` (default `OPEN`).
- Q: ¿Qué responde la creación? → A: `201 Created` (API) o JSON (CLI) incluyendo la clasificación
  completa, `is_duplicate` (bool) y `duplicate_of` (list[str] con todos los equivalentes abiertos,
  del más antiguo al más reciente).
- Q: ¿Cuál es el criterio exacto de duplicado abierto? → A: coincidencia por
  `duplicate_group_key` únicamente en incidentes con estado abierto (`OPEN`, `IN_PROGRESS`,
  `ESCALATION_REQUIRED`), excluyendo incidentes `RESOLVED` y el propio identificador recién
  creado.
- Q: ¿Qué contratos exponen la auditoría de SLA? → A: `GET /api/v1/incidents/{incident_id}/sla`
  y CLI `sla`, con `reference_time` opcional (ISO 8601) para evaluaciones deterministas; retorna
  `404 Not Found` si no existe el incidente y `422 Unprocessable Entity` si
  `reference_time < created_at` (código de salida 1 en CLI).
- Q: ¿Incluye el hito transiciones explícitas de estado? → A: No: no hay comandos de transición;
  el estado se fija en la creación (opcional, default `OPEN`) y el ciclo de vida se consulta.
- Q: ¿Dónde se consulta el ciclo de vida de un incidente individual? → A: Consulta dedicada
  `GET /api/v1/incidents/{incident_id}` y CLI `show`, que devuelve estado, clasificación y marcas
  de tiempo.
- Q: ¿Qué pasa al crear con un `incident_id` que ya existe? → A: Se rechaza como conflicto
  (`409 Conflict` en API / código de salida 1 en CLI) sin modificar el existente.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Creación persistente del incidente (Priority: P1)

Como responsable de operaciones, quiero que cada reporte que llega quede guardado de forma
persistente con su clasificación de triaje, para que el incidente exista oficialmente y pueda
consultarse después desde cualquier interfaz.

**Why this priority**: Sin creación persistente no hay ciclo de vida que consultar ni duplicados
que comparar: es la base sobre la que descansan el aviso de duplicados y la auditoría de SLA.

**Independent Test**: Se puede probar por completo creando un incidente nuevo con título y texto
de reporte válidos y verificando que la respuesta confirma el almacenamiento con su clasificación,
`is_duplicate=false` y `duplicate_of=[]`, y que una consulta posterior —en una sesión distinta del
proceso que lo creó— lo encuentra intacto.

**Acceptance Scenarios**:

1. **Given** un almacén sin incidentes abiertos equivalentes, **When** se crea un incidente con
   título y texto de reporte válidos, **Then** la creación responde `201 Created` (JSON en CLI)
   con la clasificación completa (severidad, componente, equipo recomendado, clave de agrupación),
   `is_duplicate=false` y `duplicate_of=[]`.
2. **Given** una creación sin identificador de incidente, **When** se crea el incidente,
   **Then** el sistema autogenera un identificador único con formato `INC-<HEX8>` y la respuesta
   lo incluye.
3. **Given** un incidente ya creado y confirmado, **When** lo consulto después en una sesión
   distinta de la que lo creó, **Then** sigue presente con sus datos intactos: el registro
   sobrevive al proceso que lo creó.
4. **Given** un título o un texto de reporte vacío o compuesto solo de espacios, **When** se
   intenta crear el incidente, **Then** la creación se rechaza con `422 Unprocessable Entity`
   (código de salida 1 en CLI) con un mensaje que identifica el campo y nada queda almacenado.
5. **Given** un reporte al que no se aplica ninguna regla de triaje, **When** se intenta crear,
   **Then** la creación se rechaza con un error explícito de clasificación y nada queda
   almacenado.
6. **Given** un identificador de incidente ya registrado, **When** se intenta crear otro
   incidente con ese mismo identificador, **Then** la creación se rechaza como conflicto
   (`409 Conflict` en API / código de salida 1 en CLI) y el incidente existente queda intacto.

---

### User Story 2 - Aviso de duplicado equivalente abierto (Priority: P1)

Como responsable de operaciones, quiero que al crear un incidente el sistema me avise si ya
existía otro equivalente abierto, para no duplicar esfuerzo y enlazar el trabajo ya en curso.

**Why this priority**: Es el segundo requerimiento explícito del hito: convierte la creación en
una herramienta de deduplicación operativa; sin él, los reportes repetidos generan trabajo
duplicado.

**Independent Test**: Se puede probar por completo creando dos reportes equivalentes seguidos y
verificando que el segundo responde `is_duplicate=true` con el identificador del existente en
`duplicate_of`, y que un reporte sin equivalente abierto responde `is_duplicate=false` y
`duplicate_of=[]`.

**Acceptance Scenarios**:

1. **Given** un incidente abierto por caída del gateway de pagos, **When** llega un reporte
   equivalente (misma clave de agrupación), **Then** la creación responde `201 Created` con
   `is_duplicate=true` y `duplicate_of` contiene el identificador del incidente existente.
2. **Given** un incidente equivalente que ya fue resuelto, **When** llega un reporte con la misma
   clave de agrupación, **Then** la creación responde `is_duplicate=false` y `duplicate_of=[]`:
   solo los incidentes no resueltos cuentan como duplicados abiertos.
3. **Given** un reporte cuya clave de agrupación no coincide con ningún incidente no resuelto,
   **When** se crea, **Then** la respuesta incluye `is_duplicate=false` y `duplicate_of=[]`.
4. **Given** dos incidentes abiertos equivalentes de distinta antigüedad, **When** llega un tercer
   reporte con la misma clave de agrupación, **Then** `duplicate_of` lista ambos identificadores
   del más antiguo al más reciente.

---

### User Story 3 - Auditoría de SLA reproducible (Priority: P2)

Como SRE, quiero consultar cómo va el SLA de un incidente en cualquier instante de referencia
—pasado o presente—, para auditar incumplimientos sin depender del momento en que consulto.

**Why this priority**: Es el tercer requerimiento explícito del hito; depende de la creación
persistente (User Story 1) para existir, pero aporta valor por sí sola una vez que hay incidentes
registrados.

**Independent Test**: Se puede probar por completo creando un incidente y auditando su SLA con
referencias anteriores y posteriores al vencimiento, verificando minutos consumidos,
incumplimiento y reproducibilidad.

**Acceptance Scenarios**:

1. **Given** un incidente crítico (P0) registrado, **When** audito su SLA con una referencia
   anterior al vencimiento de su SLA de resolución, **Then** la auditoría muestra los minutos
   consumidos y el SLA vigente, sin incumplimiento.
2. **Given** un incidente crítico (P0) registrado, **When** audito su SLA con una referencia
   posterior al vencimiento, **Then** la auditoría muestra el SLA incumplido.
3. **Given** un incidente de severidad media (P2) registrado el viernes
   `2026-11-06T17:00:00`, **When** audito su SLA con referencia el lunes `2026-11-09T09:00:00`,
   **Then** la auditoría devuelve `elapsed_minutes=120` (60 el viernes + 60 el lunes: el fin de
   semana no consumió SLA), `allowed_minutes=480`, `remaining_minutes=360`, `is_breached=false` y
   `requires_escalation=false`.
4. **Given** un incidente registrado y una marca de referencia fija, **When** repito la auditoría,
   **Then** el resultado es idéntico en cada repetición.
5. **Given** un identificador de incidente que no está registrado, **When** audito su SLA,
   **Then** la consulta responde `404 Not Found` (error y código de salida 1 en CLI), sin
   resultado parcial.
6. **Given** una marca de referencia anterior a la creación del incidente, **When** audito su
   SLA, **Then** la consulta se rechaza con `422 Unprocessable Entity` (código de salida 1 en
   CLI).

---

### User Story 4 - Ciclo de vida consultable (Priority: P3)

Como responsable de operaciones, quiero consultar el estado del ciclo de vida de un incidente
registrado por su identificador, para saber en qué punto está sin recorrer el resumen global de
activos.

**Why this priority**: Amplía la consulta del hito anterior con la vista individual; la creación y
la auditoría ya entregan valor sin ella.

**Independent Test**: Se puede probar por completo creando un incidente y consultándolo por
identificador (`GET /api/v1/incidents/{incident_id}` / CLI `show`), verificando estado,
clasificación y marcas de tiempo.

**Acceptance Scenarios**:

1. **Given** un incidente registrado, **When** consulto su ciclo de vida por identificador,
   **Then** obtengo su estado actual, severidad, componente, equipo recomendado, clave de
   agrupación y marca de creación.
2. **Given** un identificador que no corresponde a ningún incidente registrado, **When** consulto
   su ciclo de vida, **Then** la consulta responde `404 Not Found` (código de salida 1 en CLI),
   sin resultado parcial.

---

### User Story 5 - Paridad entre web y terminal (Priority: P2)

Como usuaria de IncidentOps, quiero las mismas capacidades de creación, aviso de duplicados y
auditoría de SLA desde la API HTTP y desde la CLI, para confiar en que ambas interfaces reflejan
la misma realidad operativa.

**Why this priority**: La paridad es un principio del producto: ambas interfaces comparten los
mismos casos de uso y solo cambia la presentación; sin ella, los reportes divergen.

**Independent Test**: Se puede probar por completo creando el mismo reporte del fixture canónico
por ambas interfaces (`POST /api/v1/incidents` / CLI `create`) y comparando las respuestas campo
por campo, y auditando el mismo incidente con la misma referencia (`GET .../sla` / CLI `sla`).

**Acceptance Scenarios**:

1. **Given** el mismo reporte del fixture canónico sobre el mismo almacén, **When** lo creo por
   HTTP (`POST /api/v1/incidents`) y por CLI (`create`), **Then** ambas respuestas confirman la
   misma creación: misma clasificación, mismo estado inicial y el mismo aviso de duplicado
   (`is_duplicate` y `duplicate_of` idénticos).
2. **Given** un incidente registrado y una marca de referencia fija, **When** audito su SLA por
   HTTP (`GET /api/v1/incidents/{incident_id}/sla`) y por CLI (`sla`), **Then** ambas interfaces
   devuelven la misma evaluación campo por campo.

---

### Edge Cases

- ¿Crear un incidente con un identificador que ya existe sobrescribe el existente? No: la creación
  se rechaza como conflicto (`409 Conflict` en API / código de salida 1 en CLI) y el registro
  existente queda intacto.
- ¿El aviso de duplicado bloquea la creación? No: crea y advierte; el aviso es informativo.
- ¿Un incidente resuelto genera aviso de duplicado? Nunca: solo los estados no resueltos (`OPEN`,
  `IN_PROGRESS`, `ESCALATION_REQUIRED`) cuentan como duplicados abiertos.
- ¿El propio incidente que se crea se considera su propio duplicado? No: la búsqueda de
  duplicados excluye el identificador recién creado.
- ¿Qué pasa si la referencia de la auditoría es anterior a la creación del incidente? La consulta
  se rechaza con `422 Unprocessable Entity` (código de salida 1 en CLI); nunca produce minutos
  negativos ni una evaluación con minutos en cero.
- ¿Qué pasa si la auditoría se pide sin marca de referencia? Se usa el instante actual de la
  consulta; la evaluación sigue siendo determinista para una referencia dada.
- ¿Qué pasa si se omite el identificador en la creación? Se autogenera uno único con formato
  `INC-<HEX8>` (8 dígitos hexadecimales).
- ¿Qué pasa si el estado provisto en la creación no pertenece al vocabulario cerrado? La creación
  se rechaza con `422 Unprocessable Entity` (código de salida 1 en CLI).
- ¿Qué pasa si se crea un incidente directamente con estado resuelto? Se permite (pertenece al
  vocabulario cerrado): queda sin marca de resolución (la creación no acepta ese campo), su
  auditoría de SLA evalúa contra la marca de referencia y nunca cuenta como duplicado abierto
  para otros reportes.
- ¿Un reporte sin regla de triaje aplicable se crea con una clasificación por defecto? No: es un
  error explícito y no se almacena nada.
- ¿Se puede auditar el SLA de un incidente resuelto? Sí: la auditoría es una vista de solo lectura
  sobre el registro y la marca de referencia; no modifica el incidente.
- ¿En qué orden llega `duplicate_of`? Del más antiguo al más reciente: un orden determinista que
  no depende del momento de la consulta.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: El sistema MUST permitir crear incidentes de forma persistente con campos
  obligatorios `title` y `raw_text`, y campos opcionales `incident_id` (autogenerado `INC-<HEX8>`
  si se omite), `created_at` (instante actual si se omite) y `status` (default `OPEN`); el
  incidente se clasifica con las reglas de triaje vigentes y la respuesta confirma la creación
  (`201 Created` en API / JSON en CLI) con la clasificación completa, `is_duplicate` y
  `duplicate_of`.
- **FR-002**: La creación MUST validar sus entradas con las reglas compartidas del caso de uso:
  un `title` o `raw_text` vacío o compuesto solo de espacios se rechaza con
  `422 Unprocessable Entity` (código de salida 1 en CLI) con un mensaje que identifica el campo,
  y no almacena nada.
- **FR-003**: En el momento de la creación el sistema MUST buscar incidentes equivalentes no
  resueltos (misma clave de agrupación) e incluir en la respuesta `is_duplicate` (bool) y
  `duplicate_of` (lista de identificadores de todos los equivalentes abiertos, del más antiguo al
  más reciente); el aviso es informativo y no bloquea la creación.
- **FR-004**: La búsqueda de duplicados MUST considerar únicamente estados abiertos (`OPEN`,
  `IN_PROGRESS`, `ESCALATION_REQUIRED`), excluyendo los incidentes `RESOLVED` y el propio
  identificador recién creado.
- **FR-005**: El sistema MUST permitir auditar el SLA de un incidente registrado por su
  identificador (`GET /api/v1/incidents/{incident_id}/sla` / CLI `sla`), para una marca de tiempo
  de referencia opcional en formato ISO 8601 (si se omite, el instante actual de la consulta),
  devolviendo la evaluación vigente: severidad, minutos consumidos, minutos permitidos, minutos
  restantes, incumplimiento y requerimiento de escalamiento.
- **FR-006**: La auditoría de SLA MUST ser reproducible: la misma marca de referencia produce
  siempre la misma evaluación, y la referencia puede ser pasada o presente.
- **FR-007**: La auditoría de un identificador no registrado MUST responder `404 Not Found`
  (código de salida 1 en CLI), sin resultado parcial.
- **FR-008**: La auditoría con una marca de referencia anterior a la creación del incidente MUST
  responder `422 Unprocessable Entity` (código de salida 1 en CLI); nunca produce minutos
  negativos.
- **FR-009**: La evaluación de SLA MUST aplicar la tabla normativa vigente (P0 60 min y P1 240 min
  con cobertura 24x7; P2 480 min y P3 1440 min en horario hábil L–V 08:00–18:00), con
  incumplimiento estricto y umbral preventivo de escalamiento del 75 %, recibiendo siempre una
  referencia explícita.
- **FR-010**: El ciclo de vida del incidente MUST quedar registrado y consultable por
  identificador (`GET /api/v1/incidents/{incident_id}` / CLI `show`): estado actual, severidad,
  componente, equipo recomendado, clave de agrupación y marca de creación; un identificador no
  registrado responde `404 Not Found`.
- **FR-011**: La creación con un `incident_id` ya existente MUST rechazarse como conflicto
  (`409 Conflict` en API / código de salida 1 en CLI) sin modificar el incidente existente.
- **FR-012**: Creación, aviso de duplicados, auditoría de SLA y consulta del ciclo de vida MUST
  estar disponibles por API HTTP y por CLI con el mismo comportamiento observable (misma
  clasificación, mismo aviso y misma evaluación para el mismo almacén y la misma referencia); la
  validación de entradas se concentra en el caso de uso compartido y ninguna interfaz replica
  reglas de negocio.
- **FR-013**: El estado provisto en la creación MUST pertenecer al vocabulario cerrado (`OPEN`,
  `IN_PROGRESS`, `ESCALATION_REQUIRED`, `RESOLVED`); un valor inválido se rechaza con
  `422 Unprocessable Entity` (código de salida 1 en CLI). Este hito no incluye comandos de
  transición de estado: el ciclo de vida se consulta, no se transiciona.

### Key Entities *(include if feature involves data)*

- **Incidente registrado**: reporte clasificado y almacenado de forma persistente; identificado
  por su identificador único (provisto y validado, o autogenerado con formato `INC-<HEX8>`) y
  descrito por título, texto del reporte, componente, severidad, estado del ciclo de vida, equipo
  recomendado, clave de agrupación de duplicados, marca de creación y, si aplica, marca de
  resolución.
- **Aviso de duplicado abierto**: indicación informativa en la respuesta de creación compuesta por
  `is_duplicate` (bool) y `duplicate_of` (lista de identificadores de todos los incidentes
  equivalentes no resueltos con la misma clave de agrupación, ordenados del más antiguo al más
  reciente).
- **Auditoría de SLA**: evaluación determinista del SLA de un incidente registrado para una marca
  de referencia: severidad, minutos consumidos, minutos permitidos, minutos restantes,
  indicador de incumplimiento e indicador de escalamiento.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: El 100 % de los incidentes creados sobrevive a la sesión que los creó y es
  consultable después por identificador desde cualquiera de las dos interfaces.
- **SC-002**: El 100 % de las creaciones con un equivalente abierto no resuelto responde
  `is_duplicate=true` con su identificador en `duplicate_of`, y el 100 % de las creaciones sin
  equivalente responde `is_duplicate=false` y `duplicate_of=[]`.
- **SC-003**: La misma auditoría de SLA con la misma marca de referencia produce resultados
  idénticos en el 100 % de las repeticiones y en ambas interfaces.
- **SC-004**: Un responsable de operaciones completa el ciclo crear → detectar duplicado →
  auditar SLA en menos de 1 minuto desde cualquiera de las dos interfaces.
- **SC-005**: El 100 % de las entradas inválidas (título o texto vacíos, estado fuera del
  vocabulario, referencia anterior a la creación) es rechazado sin almacenar nada, y el 100 % de
  las creaciones con identificador existente es rechazado con conflicto sin modificar el
  original.

## Assumptions

- `title` es un metadato descriptivo obligatorio: la clasificación (severidad, componente, equipo,
  clave de agrupación) deriva del texto del reporte (`raw_text`) con las reglas de triaje
  vigentes, sin cambios respecto de H001. El título acepta hasta 256 caracteres (default
  documentado en data-model.md).
- El `incident_id` provisto se valida con las reglas vigentes (no vacío, hasta 64 caracteres);
  si se omite, se autogenera uno único con formato `INC-<HEX8>` (8 dígitos hexadecimales).
- El `created_at` provisto debe estar en formato ISO 8601; si se omite, se usa el instante actual
  de la creación.
- `duplicate_of` lista todos los equivalentes abiertos, del más antiguo al más reciente: un orden
  determinista que no depende del momento de la consulta.
- El aviso de duplicado es informativo: crea y advierte, nunca bloquea ni fusiona
  automáticamente.
- "Equivalente" significa misma clave de agrupación de duplicados producida por el triaje vigente;
  "abierto" significa estado no resuelto (`OPEN`, `IN_PROGRESS`, `ESCALATION_REQUIRED`).
- Este hito no incluye transiciones de estado explícitas: el estado se fija en la creación
  (opcional, default `OPEN`, vocabulario cerrado) y el ciclo de vida se consulta. El triaje
  stateless de H001 se conserva sin cambios; la creación es una capacidad nueva que clasifica y
  persiste.
- La auditoría de SLA hereda la semántica vigente del dominio: minutos de reloj para P0/P1
  (cobertura 24x7), minutos hábiles (L–V 08:00–18:00) para P2/P3, incumplimiento estricto y umbral
  preventivo del 75 %.
- La auditoría y la consulta del ciclo de vida son de solo lectura: no crean, modifican ni
  resuelven incidentes.
- Fuera de alcance: transiciones de estado explícitas, autenticación, autorización,
  multi-tenancy, paginación, fusión automática de duplicados y notificaciones proactivas.
