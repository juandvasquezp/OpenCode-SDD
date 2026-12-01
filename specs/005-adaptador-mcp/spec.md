# Feature Specification: Adaptador primario MCP para clientes LLM (H005)

**Feature Branch**: `005-adaptador-mcp`

**Created**: 2026-11-28

**Status**: Draft

**Input**: User description: "Necesitamos que un cliente LLM descubra y ejecute los casos de uso
de IncidentOps (triaje, creación, resumen, SLA, ciclo de vida y salud) mediante herramientas MCP,
sin duplicar lógica de negocio y sin contaminar el canal del protocolo."

**Hito**: H005 — Adaptador MCP para clientes LLM (`docs/ROADMAP.md`)

**Decisión de respaldo**: ADR-005 — Adaptador primario MCP con el SDK oficial v2 sobre stdio
(`docs/adr/005-adaptador-mcp-sdk-oficial-stdio.md`)

## Clarifications

### Session 2026-11-28

- Q: ¿Qué transporte usa el adaptador? → A: `stdio` (default del SDK): el cliente LLM lanza el
  servidor como proceso hijo; no se abre puerto, no hay autenticación y no se adopta
  `streamable-http` en este hito.
- Q: ¿El adaptador puede construir repositorios o servicios? → A: No. Se compone con
  `create_incident_service()` de la fábrica de adaptadores de salida; nunca importa
  repositorios concretos, `sqlite3`, `psycopg`, `pgvector` ni librerías de agentes.
- Q: ¿Cómo se reportan los errores al modelo? → A: Como fallas de herramienta identificables
  (`ToolError`) con prefijo estable: `invalid_argument`, `not_found`, `conflict`,
  `configuration`, `storage_unavailable` o `internal_error`. Un error no se degrada a un mensaje
  genérico.
- Q: ¿Qué pasa con `stdout`? → A: Queda reservado al protocolo JSON-RPC. Todo diagnóstico se
  emite por `stderr`; un `print` accidental en `stdout` rompe la sesión y es un defecto.
- Q: ¿Los docstrings son contrato? → A: Sí. El cliente LLM decide cuándo invocar cada herramienta
  con esa descripción, así que debe ser multilínea y declarar funcionamiento y efectos,
  argumentos, salida y errores.
- Q: ¿Se comparte estado entre sesiones? → A: No con el default `sqlite:///:memory:`: cada
  proceso tiene su propio almacén efímero. Para conservar datos se configura un archivo SQLite o
  PostgreSQL.
- Q: ¿Qué NO incluye el hito? → A: Transporte `streamable-http`, autenticación, TLS,
  multi-cliente concurrente, métricas/observabilidad y proveedores de LLM concretos: fuera de
  alcance.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Clasificar un reporte desde el cliente LLM (Priority: P1)

Como cliente LLM que asiste a un equipo de soporte, quiero clasificar un reporte de incidente sin
registrarlo, para recomendar severidad, componente y equipo antes de decidir si conviene abrirlo.

**Why this priority**: Es el caso de uso más frecuente y el único que no requiere escritura:
entrega valor por sí solo y demuestra que el adaptador reutiliza el triaje determinista sin
duplicarlo.

**Independent Test**: Se puede probar por completo invocando la herramienta de clasificación con
un reporte canónico y comparando su salida con la del caso de uso compartido, verificando además
que el almacén queda vacío.

**Acceptance Scenarios**:

1. **Given** un reporte de caída total del gateway de pagos con errores HTTP 502, **When** el
   cliente LLM invoca la clasificación, **Then** obtiene la misma severidad, componente, equipo
   recomendado, clave de duplicados y justificación que el caso de uso compartido, y el incidente
   no queda registrado.
2. **Given** un reporte vacío, **When** el cliente LLM invoca la clasificación, **Then** recibe un
   error de validación identificable sobre el texto crudo y el almacén no cambia.

---

### User Story 2 - Registrar un incidente con su clasificación (Priority: P1)

Como cliente LLM que asiste a un equipo de soporte, quiero registrar un incidente con su
clasificación y saber si ya existe otro equivalente abierto, para no duplicar el trabajo del
equipo.

**Why this priority**: Es la única operación que persiste estado; sin ella el cliente LLM solo
puede opinar, no operar. Comparte el contrato de creación de REST y CLI.

**Independent Test**: Se puede probar por completo registrando un incidente por la herramienta,
consultando después su ciclo de vida y repitiendo el registro con el mismo identificador para
verificar el conflicto.

**Acceptance Scenarios**:

1. **Given** un almacén limpio y un incidente nuevo, **When** el cliente LLM lo registra, **Then**
   queda persistido en estado `OPEN` con su clasificación y luego es consultable por su
   identificador.
2. **Given** un incidente nuevo sin identificador, **When** el cliente LLM lo registra, **Then**
   el servidor autogenera un identificador con formato `INC-<HEX8>`.
3. **Given** un incidente ya registrado, **When** el cliente LLM intenta registrarlo otra vez con
   el mismo identificador, **Then** recibe un conflicto identificable y el incidente existente no
   se modifica.

---

### User Story 3 - Consultar la operación en solo lectura (Priority: P2)

Como cliente LLM que asiste a un equipo de soporte, quiero consultar el resumen de incidentes
activos, auditar el SLA de uno concreto y ver su ciclo de vida, para responder preguntas
operativas sin alterar el estado.

**Why this priority**: Aporta el contexto operativo que hace útil la clasificación y la creación,
pero depende de que existan incidentes registrados.

**Independent Test**: Se puede probar por completo sobre un almacén sembrado de control,
comparando cada consulta con la del caso de uso compartido y verificando que el almacén no cambia.

**Acceptance Scenarios**:

1. **Given** un almacén vacío, **When** el cliente LLM pide el resumen de activos, **Then**
   obtiene cero incidentes, cero incumplimientos y una lista vacía.
2. **Given** un almacén con incidentes activos y resueltos de control, **When** el cliente LLM
   pide el resumen con una marca de referencia, **Then** el resultado coincide con el del caso de
   uso compartido y excluye los resueltos.
3. **Given** un filtro de componente vacío, **When** el cliente LLM pide el resumen, **Then**
   recibe un error de validación identificable sobre el componente.
4. **Given** un incidente crítico creado a las 10:00, **When** el cliente LLM audita su SLA a las
   12:00, **Then** obtiene 120 minutos consumidos, el máximo permitido, el incumplimiento y la
   necesidad de escalamiento, igual que el caso de uso compartido.
5. **Given** un identificador inexistente, **When** el cliente LLM audita su SLA, **Then** recibe
   un error de no encontrado identificable.
6. **Given** un incidente creado a las 10:00, **When** el cliente LLM audita su SLA con una
   referencia anterior a la creación, **Then** recibe un error de validación sobre la referencia.
7. **Given** un incidente registrado y resuelto, **When** el cliente LLM consulta su ciclo de
   vida, **Then** obtiene su estado, clasificación, marca de creación y marca de resolución.

---

### User Story 4 - Diagnosticar la conectividad del almacén (Priority: P2)

Como cliente LLM que asiste a un equipo de soporte, quiero comprobar si el almacén responde, para
distinguir un fallo de infraestructura de un error en mi propia petición.

**Why this priority**: Evita que el modelo interprete un fallo de conectividad como un error de
negocio y permite explicar la causa real; no requiere datos de incidentes.

**Independent Test**: Se puede probar por completo con un almacén accesible y con un doble que
reporta no disponible, verificando el diagnóstico en ambos casos.

**Acceptance Scenarios**:

1. **Given** un almacén accesible, **When** el cliente LLM consulta la salud, **Then** obtiene
   `status: ok` y `database: connected`.
2. **Given** un almacén que no responde, **When** el cliente LLM consulta la salud, **Then**
   obtiene `status: error` y `database: unavailable` sin excepción: el diagnóstico se lee.

---

### User Story 5 - Descubrir y entender las herramientas (Priority: P3)

Como cliente LLM, quiero descubrir las herramientas disponibles y leer descripciones completas,
para elegir la correcta y construir argumentos válidos sin conocimiento previo del sistema.

**Why this priority**: El descubrimiento es la puerta de entrada a todo lo demás y convierte los
docstrings en contrato público; sin él, las historias anteriores no serían utilizables por un
modelo.

**Independent Test**: Se puede probar por completo listando las herramientas del servidor y
verificando nombres, anotaciones y secciones de cada descripción.

**Acceptance Scenarios**:

1. **Given** el servidor MCP en ejecución, **When** el cliente lista herramientas, **Then**
   encuentra exactamente las siete capacidades comprometidas (las seis de H005 más la búsqueda por
   similitud de `specs/006-duplicados-semanticos/spec.md`).
2. **Given** el catálogo de herramientas, **When** el cliente inspecciona cada descripción,
   **Then** es multilínea y declara funcionamiento, argumentos, salida y errores.
3. **Given** el catálogo de herramientas, **When** el cliente inspecciona sus anotaciones,
   **Then** la creación no es de solo lectura y las consultas sí lo son.
4. **Given** el protocolo sobre `stdio`, **When** el cliente invoca cualquier herramienta,
   **Then** `stdout` queda vacío y el diagnóstico va a `stderr`.
5. **Given** una configuración de almacén en memoria, **When** la fábrica compone el servicio,
   **Then** el adaptador MCP usa ese repositorio y responde a la consulta de salud.

---

### Edge Cases

- ¿Qué pasa con un texto crudo vacío o de más de 8.000 caracteres? Error de validación
  identificable; el almacén no cambia.
- ¿Qué pasa con un identificador de más de 64 caracteres? Error de validación identificable.
- ¿Qué pasa si se registra un identificador ya existente? Conflicto identificable; el incidente
  existente no se sobrescribe.
- ¿Qué pasa si se audita un incidente inexistente? Error de no encontrado identificable.
- ¿Qué pasa si la referencia de SLA es anterior a la creación? Error de validación sobre la
  referencia.
- ¿Qué pasa si el almacén no responde? La salud devuelve el diagnóstico de error sin excepción;
  las operaciones que sí lo requieren reportan almacén no disponible.
- ¿Se conservan los incidentes entre sesiones? No con el default en memoria: cada proceso tiene su
  propio almacén efímero; para persistir se configura archivo SQLite o PostgreSQL.
- ¿Un `print` de diagnóstico rompe la sesión? Sí: `stdout` pertenece al protocolo; el defecto se
  detecta con una prueba que exige `stdout` vacío.
- ¿El adaptador duplica reglas de negocio? No: toda validación, clasificación y cálculo de SLA se
  delega en el caso de uso compartido.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: El sistema MUST exponer un adaptador primario MCP sobre `stdio` que publique las
  herramientas de clasificación, registro, resumen de activos, auditoría de SLA, ciclo de vida,
  búsqueda por similitud (incorporada por `specs/006-duplicados-semanticos/spec.md`) y chequeo de
  salud.
- **FR-002**: Todas las herramientas MUST delegar en `IncidentService`; el adaptador MUST NOT
  reimplementar triaje, SLA, validaciones ni agrupación de duplicados.
- **FR-003**: El adaptador MUST componerse con `create_incident_service()` de la fábrica de
  adaptadores de salida y MUST NOT importar repositorios concretos, `sqlite3`, `psycopg`,
  `pgvector` ni librerías de agentes.
- **FR-004**: La clasificación por MCP MUST devolver exactamente los mismos campos que el caso de
  uso compartido y MUST NOT persistir el incidente.
- **FR-005**: El registro por MCP MUST persistir el incidente en estado `OPEN`, autogenerar el
  identificador `INC-<HEX8>` cuando se omita y rechazar identificadores repetidos sin modificar el
  existente.
- **FR-006**: El resumen por MCP MUST incluir solo incidentes activos, ordenar por severidad y
  antigüedad, y devolver ceros cuando no haya coincidencias.
- **FR-007**: La auditoría de SLA por MCP MUST ser determinista para la referencia dada y MUST
  rechazar referencias anteriores a la creación del incidente.
- **FR-008**: El ciclo de vida por MCP MUST devolver estado, clasificación, creación y resolución
  (nula si sigue abierto).
- **FR-009**: El chequeo de salud por MCP MUST ejecutar la verificación en vivo del almacén y MUST
  devolver el diagnóstico (`ok`/`error`, `connected`/`unavailable`) sin lanzar excepción cuando el
  motor no responde.
- **FR-010**: Toda falla anticipada MUST llegar al cliente como falla de herramienta con prefijo
  estable (`invalid_argument`, `not_found`, `conflict`, `configuration`, `storage_unavailable`,
  `internal_error`) y mensaje en español.
- **FR-011**: Cada herramienta MUST declarar una descripción multilínea con funcionamiento y
  efectos, argumentos (formato ISO 8601 y semántica de `None`), estructura de salida y errores
  posibles; las consultas MUST anotarse como solo lectura.
- **FR-012**: El adaptador MUST escribir todo diagnóstico en `stderr` y MUST dejar `stdout` vacío
  durante toda la sesión.

### Requisitos No Funcionales (RNF)

- **RNF-001**: Aislamiento de pruebas — la suite MUST pasar sin red, sin cliente LLM, sin daemon
  Docker y sin PostgreSQL: repositorio `sqlite:///:memory:` y dobles de prueba.
- **RNF-002**: Fronteras estáticas — Ruff MUST prohibir en dominio y aplicación `mcp`, `langgraph`,
  `langchain_core`, `langchain_google_genai` y `pgvector`; en el adaptador primario MUST prohibir
  las librerías de agentes y los adaptadores concretos de salida (composición solo por fábrica).
- **RNF-003**: Paridad de contrato — la salida JSON de cada herramienta MUST contener los mismos
  campos que la respuesta equivalente de REST y CLI; solo cambia la presentación.
- **RNF-004**: Determinismo del contrato de descubrimiento — nombres, anotaciones y secciones de
  las descripciones MUST ser estables y verificables por pruebas automatizadas.

### Key Entities *(include if feature involves data)*

- **Herramienta MCP**: capacidad publicada por el adaptador, con nombre, descripción multilínea,
  esquema de argumentos y anotación de solo lectura o escritura.
- **Falla de herramienta**: error anticipado del caso de uso traducido a un mensaje con prefijo
  estable que el modelo puede leer y corregir.
- **Sesión `stdio`**: proceso hijo del cliente LLM cuyo `stdout` transporta JSON-RPC y cuyo
  `stderr` transporta diagnóstico.
- **Almacén activo**: repositorio seleccionado por `DATABASE_URL` (default
  `sqlite:///:memory:`), del que dependen el registro, las consultas y la salud.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: El 100 % de las invocaciones de clasificación, resumen, SLA y ciclo de vida devuelve
  los mismos campos que el caso de uso compartido para el mismo caso de control.
- **SC-002**: El 100 % de los registros con identificador nuevo se persiste y es consultable, y el
  100 % de los identificadores repetidos produce conflicto sin sobrescribir.
- **SC-003**: El 100 % de las fallas anticipadas llega al cliente con un prefijo estable y un
  mensaje en español; ninguna se degrada a un error genérico del SDK.
- **SC-004**: El 100 % de las sesiones mantiene `stdout` vacío y emite el diagnóstico por `stderr`.
- **SC-005**: El 100 % de las herramientas publica una descripción multilínea con las cuatro
  secciones exigidas y la suite completa pasa sin red ni servicios externos.

## Assumptions

- ADR-005 respalda esta feature: SDK oficial v2 (`mcp`, `MCPServer`), transporte `stdio`,
  composición por fábrica y errores vía `ToolError`.
- La constitución (Principio II) ya reserva el hueco del adaptador MCP; este hito no la enmienda.
- El default de `DATABASE_URL` sigue siendo `sqlite:///:memory:`; la persistencia entre sesiones
  exige configuración explícita.
- Las descripciones de las herramientas son contrato público: cambiarlas puede alterar la
  elección del modelo y exige actualizar las pruebas de descubrimiento.
- La paridad de campos con REST y CLI es una restricción permanente heredada de la arquitectura
  hexagonal, no una meta puntual de este hito.
- Fuera de alcance: transporte `streamable-http`, autenticación, TLS, métricas, proveedores de
  LLM concretos y despliegue en nube.

## Trazabilidad escenario → prueba

| Escenario | Prueba de aceptación |
| :--- | :--- |
| US1-esc1 | `tests/test_bdd_mcp_server.py::test_bdd_mcp_triage_clasifica_igual_que_el_servicio` |
| US1-esc2 | `tests/test_bdd_mcp_server.py::test_bdd_mcp_triage_rechaza_texto_vacio` |
| US2-esc1 | `tests/test_bdd_mcp_server.py::test_bdd_mcp_create_persiste_y_es_visible` |
| US2-esc2 | `tests/test_bdd_mcp_server.py::test_bdd_mcp_create_autogenera_identificador` |
| US2-esc3 | `tests/test_bdd_mcp_server.py::test_bdd_mcp_create_conflicto_por_identificador` |
| US3-esc1 | `tests/test_bdd_mcp_server.py::test_bdd_mcp_summary_almacen_vacio` |
| US3-esc2 | `tests/test_bdd_mcp_server.py::test_bdd_mcp_summary_paridad_con_el_servicio` |
| US3-esc3 | `tests/test_bdd_mcp_server.py::test_bdd_mcp_summary_componente_vacio` |
| US3-esc4 | `tests/test_bdd_mcp_server.py::test_bdd_mcp_sla_paridad_con_el_servicio` |
| US3-esc5 | `tests/test_bdd_mcp_server.py::test_bdd_mcp_sla_inexistente` |
| US3-esc6 | `tests/test_bdd_mcp_server.py::test_bdd_mcp_sla_referencia_anterior_a_la_creacion` |
| US3-esc7 | `tests/test_bdd_mcp_server.py::test_bdd_mcp_lifecycle_consulta_ciclo_de_vida` |
| US4-esc1 | `tests/test_bdd_mcp_server.py::test_bdd_mcp_health_ok` |
| US4-esc2 | `tests/test_bdd_mcp_server.py::test_bdd_mcp_health_no_disponible` |
| US5-esc1 | `tests/test_bdd_mcp_server.py::test_bdd_mcp_expone_las_siete_herramientas` |
| US5-esc2 | `tests/test_bdd_mcp_server.py::test_bdd_mcp_docstrings_detallados` |
| US5-esc3 | `tests/test_bdd_mcp_server.py::test_bdd_mcp_anotaciones_solo_lectura` |
| US5-esc4 | `tests/test_bdd_mcp_server.py::test_bdd_mcp_no_escribe_en_stdout` |
| US5-esc5 | `tests/test_bdd_mcp_server.py::test_bdd_mcp_factory_compone_el_servicio` |

Pruebas unitarias del adaptador (complementan, no sustituyen, la aceptación BDD):
`tests/test_mcp_server.py::test_servidor_reutiliza_el_servicio_inyectado`,
`test_serializacion_json_paridad_con_cli`, `test_traduccion_de_errores_a_tool_error` y
`test_errores_no_escriben_en_stdout_y_dejan_rastro_en_stderr`.
