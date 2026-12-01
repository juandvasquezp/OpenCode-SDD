# Feature Specification: Triaje agéntico con respaldo determinista (H007)

**Feature Branch**: `007-langgraph-triage-agent`

**Created**: 2026-12-01

**Status**: Draft

**Input**: User description: "Cuando llegue un reporte de incidente (ya sea para triaje directo o
para registro completo), queremos que el sistema entienda el problema real incluso si no usa
palabras clave literales, consulte incidentes pasados parecidos como referencia de contexto y nunca
deje de responder aunque falle el servicio de IA."

**Hito**: H007 — Triaje agéntico con respaldo determinista (`docs/ROADMAP.md`)

**Decisión de respaldo**: ADR-008 — Agente de triaje con LangGraph y respaldo determinista tras un
puerto (`docs/adr/008-agente-triaje-langgraph-con-fallback.md`). La consulta de historial se apoya
en la búsqueda semántica de ADR-006 y la exposición por MCP en ADR-005.

## Clarifications

### Session 2026-12-01

- Q: ¿Qué campos nuevos trae la clasificación y en qué canales? → A: Toda clasificación se
  enriquece con `strategy` (valores `heuristic`, `langgraph_agent`, `heuristic_fallback`) y
  `similar_incident_ids` (lista de identificadores recuperados como referencia, máximo 3). En el
  registro completo el campo de estrategia se llama `triage_strategy`; en triaje directo,
  `strategy`. Los tres canales los exponen.
- Q: ¿Se rompe algo de la Semana 2 o de la Práctica Guiada de la Semana 3? → A: No. Los campos
  nuevos son aditivos con valores por defecto; cualquier contrato previo y las pruebas
  existentes siguen funcionando sin cambios.
- Q: ¿Cómo usa el agente el historial de incidentes? → A: Antes de clasificar consulta la
  búsqueda semántica sobre incidentes registrados, abiertos y resueltos (`only_open=False`), con
  `limit=3` y `min_similarity=0.45`, mediante un nodo/herramienta dedicado
  (`retrieve_similar_incidents`) para inspirar componente, equipo y clave de agrupación de forma
  consistente con el historial. Sin playbooks: la referencia es evidencia, no respuesta
  precocinada.
- Q: ¿Qué pasa si la búsqueda semántica está vacía o falla? → A: El agente continúa clasificando
  igualmente con el texto del reporte; no aborta.
- Q: ¿Cuándo se degrada al motor de reglas? → A: Regla estricta: si falta `GEMINI_API_KEY`, el
  proveedor retorna error/timeout, o el grafo produce un resultado fuera de los literales válidos
  (severidades, equipos, claves de agrupación), el agente invoca automáticamente al clasificador
  de reglas del dominio y retorna `strategy="heuristic_fallback"`.
- Q: ¿Se mantienen las validaciones de entrada? → A: Sí: identificador o texto vacíos/solo
  espacios se rechazan antes de invocar al agente o al almacenamiento (422 en API, exit 1 en CLI,
  error controlado en MCP).
- Q: ¿Cómo se compone el clasificador? → A: El punto de composición inyecta el agente con grafo
  cuando existe `GEMINI_API_KEY` y el clasificador de reglas cuando falta; el caso de uso acepta
  un clasificador inyectado y sin él delega en el motor del dominio como hasta ahora.
- Q: Si el agente recuperó antecedentes pero el modelo falla y degrada al motor de reglas,
  ¿conserva los identificadores consultados? → A: Sí: la respuesta conserva en
  `similar_incident_ids` los antecedentes efectivamente consultados (precedente del detector de
  duplicados, que conserva la evidencia); la clasificación es la del motor de reglas, pero las
  referencias documentan qué historial se consultó.
- Q: ¿Con SQLite (sin almacén vectorial) pero con credencial presente, se habilita el agente? →
  A: Sí: basta la credencial del proveedor. Sin almacén vectorial la recuperación viene vacía y
  el agente clasifica solo con el texto del reporte; el respaldo sigue disponible ante cualquier
  otro fallo.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Clasificar reportes parafraseados con criterio de guardia (Priority: P1)

Como persona de soporte, quiero que el sistema entienda el problema real de un reporte aunque no
use las palabras clave literales de las reglas, para que una caída total de cobros descrita sin
términos técnicos reciba la severidad y el equipo correctos.

**Why this priority**: Es el motivo del hito: los reportes reales llegan parafraseados y el motor
literal los clasifica mal o no los clasifica. Sin este valor, el resto de la feature es
infraestructura sin uso.

**Independent Test**: Se puede probar por completo enviando un reporte parafraseado de caída total
de cobros —sin mención de códigos de error ni palabras de urgencia— y verificando que la
clasificación resultante es crítica, del componente de pagos y del equipo del núcleo de backend,
con la estrategia agéntica visible en la respuesta.

**Acceptance Scenarios**:

1. **Given** un reporte parafraseado de caída total de cobros en el checkout que no menciona
   códigos de error ni palabras de urgencia, **When** el sistema lo clasifica, **Then** se
   considera crítico (P0), se asigna al componente de pagos y al equipo del núcleo de backend, y
   la respuesta declara que la clasificación la produjo el agente (`langgraph_agent`).
2. **Given** un identificador o un texto de reporte vacío o de solo espacios, **When** se solicita
   su clasificación, **Then** se rechaza la entrada con un error de validación antes de invocar al
   agente o al almacenamiento.

---

### User Story 2 - Clasificar con el historial de incidentes como referencia (Priority: P1)

Como responsable de guardia, quiero que la clasificación consulte los incidentes pasados parecidos
—abiertos o resueltos— como referencia de contexto, para que decisiones de componente, equipo y
agrupación de duplicados sean consistentes con la historia del sistema y no con la redacción de un
reporte aislado.

**Why this priority**: El historial es lo que distingue una clasificación informada de una
adivinación: la memoria semántica convierte incidentes previos en evidencia reutilizable.

**Independent Test**: Se puede probar por completo con incidentes previos similares presentes en
el índice semántico: la clasificación de un reporte nuevo debe citar en la respuesta los
identificadores consultados, coherentes con el componente y la clave de agrupación resultantes.

**Acceptance Scenarios**:

1. **Given** incidentes previos similares registrados en el índice semántico, **When** llega un
   reporte nuevo parecido, **Then** la clasificación consulta esos antecedentes y devuelve sus
   identificadores como referencia (a lo sumo tres) en la respuesta, coherentes con la
   clasificación emitida.
2. **Given** un índice semántico vacío o una búsqueda que no devuelve antecedentes, **When** llega
   un reporte, **Then** la clasificación continúa con el texto del reporte sin abortar y la lista
   de referencias viene vacía.

---

### User Story 3 - Nunca dejar de clasificar: respaldo determinista (Priority: P1)

Como persona de soporte, quiero que el sistema siempre devuelva una clasificación válida aunque
falte la credencial del proveedor de IA, el modelo falle o expire, o su respuesta salga del
vocabulario válido, para que la operación de triaje nunca dependa de un servicio externo.

**Why this priority**: Es la condición de disponibilidad del hito: el respaldo determinista es lo
que permite adoptar el agente sin apostar la operación a la cuota o la red del proveedor.

**Independent Test**: Se puede probar por completo con el proveedor ausente o fallido: la
clasificación resultante debe ser exactamente la del motor de reglas, válida dentro del
vocabulario, y la respuesta debe declarar que se usó el respaldo (`heuristic_fallback`).

**Acceptance Scenarios**:

1. **Given** un proveedor de IA sin credencial configurada, **When** llega un reporte, **Then**
   la clasificación degrada automáticamente al motor de reglas, es válida y la estrategia es
   `heuristic_fallback`.
2. **Given** un proveedor de IA que responde con error o expira, o con una severidad o equipo
   fuera del vocabulario válido, **When** se clasifica, **Then** la clasificación degrada al motor
   de reglas con resultado válido y estrategia `heuristic_fallback`, sin exponer el fallo al
   usuario y conservando los antecedentes consultados como referencia.

---

### User Story 4 - Paridad total entre canales (Priority: P2)

Como cliente del sistema —web, terminal o cliente LLM—, quiero recibir la misma clasificación
enriquecida con la estrategia y las referencias consultadas en cualquier canal, para no tener que
razonar sobre capacidades distintas según la interfaz.

**Why this priority**: La paridad es una restricción de calidad del hito, no su valor inicial: se
verifica una vez que las historias anteriores entregan la clasificación enriquecida.

**Independent Test**: Se puede probar por completo comparando la salida del triaje directo y del
registro completo en los tres canales sobre el mismo reporte: mismos campos de estrategia y
referencias, mismo significado.

**Acceptance Scenarios**:

1. **Given** el mismo reporte clasificado con el agente, **When** se consulta por web, terminal o
   cliente LLM —triaje directo o registro completo—, **Then** todos los canales exponen la
   estrategia aplicada y las referencias consultadas, y describen el comportamiento de respaldo
   de forma que un cliente LLM pueda razonar sobre él.

---

### Edge Cases

- ¿Qué pasa si la búsqueda semántica falla por cuota, red o almacén no disponible? El agente
  continúa clasificando con el texto del reporte, sin antecedentes y sin abortar.
- ¿Qué pasa si el modelo devuelve una severidad o equipo fuera del vocabulario cerrado? La
  clasificación degrada al motor de reglas: la evidencia del vocabulario manda sobre la respuesta
  del modelo.
- ¿Qué pasa con el primer reporte de un sistema sin historial? La recuperación no devuelve
  antecedentes y el agente clasifica solo con el texto.
- ¿Qué pasa si hay credencial del proveedor pero el almacén vectorial no está configurado? El
  agente clasifica sin referencias; el respaldo sigue disponible ante cualquier otro fallo.
- ¿Se consultan incidentes resueltos? Sí: la referencia de contexto incluye incidentes abiertos y
  resueltos, a diferencia de la detección de duplicados, que solo considera abiertos.
- ¿Cuántas referencias se devuelven? A lo sumo tres, ordenadas por similitud.
- ¿Cambian los contratos previos? No: los campos nuevos son aditivos y cualquier consumidor de las
  semanas anteriores sigue funcionando sin cambios.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: La clasificación de triaje —directa o como parte del registro— MUST poder provenir
  de un clasificador con IA que resida en `src/adapters/outbound/` e implemente
  `TriageClassifierPort`; el caso de uso MUST NOT conocer el grafo, el modelo ni el almacén
  vectorial.
- **FR-002**: El caso de uso MUST aceptar un clasificador inyectado y, cuando no exista, MUST
  delegar en el motor de reglas del dominio, reproduciendo exactamente el comportamiento previo.
- **FR-003**: Toda clasificación MUST enriquecerse con la estrategia aplicada (`heuristic`,
  `langgraph_agent`, `heuristic_fallback`) y con los identificadores de incidentes similares
  consultados como referencia (a lo sumo tres).
- **FR-004**: Antes de clasificar, el agente MUST consultar el historial por similitud semántica
  incluyendo incidentes abiertos y resueltos, con un máximo de tres antecedentes y un umbral
  mínimo de similitud de 0,45.
- **FR-005**: Si la búsqueda semántica está vacía o falla, el agente MUST continuar la
  clasificación con el texto del reporte sin abortar.
- **FR-006**: Ante falta de credencial del proveedor, error o timeout del modelo, o salida fuera
  del vocabulario cerrado (severidades, equipos, claves de agrupación), el agente MUST degradar
  automáticamente al motor de reglas y reportar `heuristic_fallback` con resultado válido,
  conservando los antecedentes consultados como referencia.
- **FR-007**: Las validaciones de entrada (identificador y texto no vacíos, longitudes máximas)
  MUST aplicarse antes de invocar al clasificador y al almacenamiento, con los mismos errores que
  el comportamiento previo (422 en web, exit 1 en terminal, error controlado en cliente LLM).
- **FR-008**: Los tres canales (web, terminal, cliente LLM) MUST exponer la estrategia y las
  referencias consultadas tanto en triaje directo como en registro completo, invocando el mismo
  caso de uso compartido.
- **FR-009**: Las herramientas del cliente LLM de triaje y registro MUST documentar en sus
  descripciones los campos nuevos, el rol de la memoria semántica y el comportamiento de
  respaldo determinista.
- **FR-010**: El punto de composición MUST conectar el agente cuando exista credencial del
  proveedor —aunque no haya almacén vectorial, en cuyo caso clasifica sin referencias— y el
  clasificador de reglas cuando falte, sin cambiar la composición del resto de adaptadores.

### Requisitos No Funcionales (RNF)

- **RNF-001**: Aislamiento de pruebas — la suite MUST pasar sin red, sin credenciales, sin daemon
  Docker y sin PostgreSQL: repositorio `:memory:`, doble del almacén semántico y LLM falso
  determinista.
- **RNF-002**: Fronteras estáticas — dominio y aplicación MUST seguir sin importar `langgraph`,
  `langchain_*`, `mcp` ni `pgvector`; el grafo vive solo en `src/adapters/outbound/` y se compone
  vía factory.
- **RNF-003**: Compatibilidad hacia atrás — los contratos previos de las semanas 2 y 3 MUST
  seguir funcionando: los campos nuevos son aditivos y ninguna prueba existente se rompe.
- **RNF-004**: Determinismo por defecto — sin credencial del proveedor, la clasificación MUST ser
  exactamente la del motor de reglas previo al hito, incluida la estrategia `heuristic`.
- **RNF-005**: Costo acotado — el modelo MUST invocarse como máximo una vez por clasificación y
  solo tras resolver la referencia de contexto.

### Key Entities

- **Clasificación enriquecida**: resultado del triaje con severidad, componente, equipo
  recomendado, clave de agrupación, justificación, estrategia aplicada e identificadores de
  incidentes similares consultados.
- **Estrategia de clasificación**: nombre estable del camino que produjo la clasificación
  (`heuristic`, `langgraph_agent`, `heuristic_fallback`).
- **Referencia de contexto**: incidente previo —abierto o resuelto— recuperado por similitud
  semántica que inspira la clasificación; a lo sumo tres por clasificación.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: El 100 % de los reportes parafraseados de caída total de cobros se clasifica como
  crítico, del componente de pagos y del equipo del núcleo de backend cuando el agente está
  activo.
- **SC-002**: El 100 % de las clasificaciones con antecedentes disponibles devuelve referencias
  coherentes con la clasificación, con un máximo de tres.
- **SC-003**: El 100 % de los fallos de credencial, modelo o vocabulario termina en una
  clasificación válida del motor de reglas con estrategia `heuristic_fallback`, sin excepción
  hacia el usuario.
- **SC-004**: El 100 % de las entradas vacías se rechaza antes de invocar al agente o al
  almacenamiento, con los mismos errores que el comportamiento previo.
- **SC-005**: Los tres canales exponen estrategia y referencias en triaje directo y registro
  completo, y la suite completa pasa sin red ni credenciales.

## Assumptions

- ADR-008 respalda la decisión estructural; la constitución (v1.2.0) permite el clasificador con
  IA tras `TriageClassifierPort` con respaldo determinista garantizado.
- El motor de reglas del dominio se conserva íntegro como *baseline* y fallback; no se eliminan ni
  debilitan reglas existentes.
- La recuperación de contexto reutiliza la búsqueda semántica de ADR-006 (incluye incidentes
  resueltos, umbral 0,45, máximo 3).
- El modelo de chat es el mismo del hito de duplicados (`GEMINI_MODEL`, default
  `gemini-3.5-flash-lite`); la credencial se lee de `GEMINI_API_KEY`.
- Fuera de alcance: reentrenamiento o evaluación de calidad del modelo, playbooks de respuesta,
  reindexación histórica y cambios en la detección de duplicados.
