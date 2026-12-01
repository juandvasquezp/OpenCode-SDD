# Feature Specification: Detección de duplicados semántica y búsqueda por similitud (H006)

**Feature Branch**: `006-duplicados-semanticos`

**Created**: 2026-12-01

**Status**: Draft

**Input**: User description: "Necesitamos reconocer que dos reportes describen el mismo incidente
aunque estén redactados distinto, sin perder el comportamiento determinista actual ni romper el
registro cuando el proveedor de embeddings o el modelo no respondan."

**Hito**: H006 — Duplicados semánticos y búsqueda por similitud (`docs/ROADMAP.md`)

**Decisión de respaldo**: ADR-006 — Búsqueda semántica con pgvector
(`docs/adr/006-busqueda-semantica-pgvector.md`) y ADR-007 — Detección de duplicados con LangGraph
y verificación por LLM (`docs/adr/007-duplicados-langgraph-llm.md`)

## Clarifications

### Session 2026-12-01

- Q: ¿Qué decide un duplicado? → A: Dos reportes son duplicados si describen la misma falla o una
  causa raíz probable compartida. Compartir componente sin compartir síntoma **no** es duplicado.
- Q: ¿Cuándo se invoca al modelo? → A: Solo si la recuperación semántica devuelve candidatos. Sin
  candidatos la respuesta es inmediata y no se consume cuota del proveedor.
- Q: ¿Qué pasa si el almacén vectorial o el modelo fallan? → A: Se degrada al detector heurístico
  por `duplicate_group_key`, que es determinista, y se marca la estrategia como `heuristic_fallback`.
  El incidente ya está persistido: la falla nunca revierte ni bloquea el registro.
- Q: ¿Qué pasa si falla la indexación del incidente recién creado? → A: Se emite un aviso por
  `stderr` y el registro se considera exitoso; la indexación es un efecto secundario recuperable.
- Q: ¿Cuándo se habilita la búsqueda semántica? → A: Solo con PostgreSQL vectorial y
  `GEMINI_API_KEY`. Con SQLite o sin credencial la herramienta responde `configuration`; no se
  degrada a búsqueda textual porque eso cambiaría el contrato observable.
- Q: ¿El payload de creación cambia? → A: No. Se conservan exactamente las mismas claves y el
  mismo significado de `is_duplicate` y `duplicate_of`, para mantener la paridad REST, CLI y MCP.
- Q: ¿Qué NO incluye el hito? → A: Reindexación masiva de incidentes históricos, reembeddings al
  cambiar de modelo, métricas de calidad del LLM y detección de duplicados contra incidentes
  resueltos: fuera de alcance.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Registrar un incidente con detección de duplicados (Priority: P1)

Como persona de soporte, quiero que al registrar un incidente el sistema me diga si ya existe otro
abierto equivalente, aunque esté redactado con otras palabras, para no duplicar el trabajo del
equipo.

**Why this priority**: Es el flujo que motiva el hito y el único que combina persistencia,
recuperación semántica y decisión. Sin él, la búsqueda por similitud sería solo una consulta
auxiliar.

**Independent Test**: Se puede probar por completo registrando un incidente con un detector
inyectado y verificando el aviso de duplicado, y repitiendo el escenario con el detector
heurístico para comprobar la paridad con el comportamiento anterior.

**Acceptance Scenarios**:

1. **Given** un detector inyectado que confirma un duplicado, **When** se registra un incidente,
   **Then** el aviso de duplicado refleja el veredicto del detector y el resto del payload
   conserva sus claves y valores.
2. **Given** un servicio sin detector inyectado y un equivalente abierto con la misma clave,
   **When** se registra un incidente, **Then** el aviso coincide con la consulta determinista del
   repositorio.
3. **Given** un almacén semántico configurado, **When** se registra un incidente, **Then** queda
   indexado con su título, su texto y su clasificación.
4. **Given** un almacén semántico que falla por cuota o red, **When** se registra un incidente,
   **Then** el incidente queda persistido y el aviso del fallo se emite por `stderr`.

---

### User Story 2 - Decidir duplicados sin malgastar el modelo (Priority: P1)

Como responsable de la plataforma, quiero que la detección consulte al modelo solo cuando hay
evidencia semántica y que se degrade sola ante fallos, para controlar costo, latencia y
disponibilidad.

**Why this priority**: Un grafo que siempre llama al modelo es caro y frágil; el valor está en el
cortocircuito y en el fallback, no solo en la respuesta del LLM.

**Independent Test**: Se puede probar por completo con dobles del almacén y del modelo: sin
candidatos no hay llamada; con candidatos el veredicto filtra identificadores inventados; ante
error del almacén o del modelo el resultado es el heurístico.

**Acceptance Scenarios**:

1. **Given** una recuperación semántica sin candidatos, **When** se detectan duplicados, **Then**
   la respuesta es inmediata, `is_duplicate` es falso y la estrategia es `semantic_short_circuit`
   sin ninguna llamada al modelo.
2. **Given** dos candidatos recuperados, **When** el modelo responde, **Then** solo se conservan
   los identificadores que existen entre los candidatos y la estrategia es
   `semantic_llm_verification`.
3. **Given** candidatos del mismo componente con otro síntoma, **When** el modelo los rechaza,
   **Then** no se marca duplicado pero se conserva la lista de candidatos como evidencia.
4. **Given** un almacén vectorial que no responde, **When** se detectan duplicados, **Then** la
   decisión es la heurística y la estrategia es `heuristic_fallback`, sin invocar al modelo.
5. **Given** un modelo que expira o no tiene credencial, **When** se detectan duplicados, **Then**
   la decisión es la heurística, la estrategia es `heuristic_fallback` y el aviso va a `stderr`.

---

### User Story 3 - Buscar incidentes parecidos (Priority: P2)

Como persona de soporte, quiero buscar incidentes parecidos por significado desde mi cliente LLM,
para encontrar antecedentes antes de registrar un reporte nuevo.

**Why this priority**: Aporta valor de consulta sobre el índice ya construido, pero depende de que
existan incidentes indexados.

**Independent Test**: Se puede probar por completo con un almacén semántico doble, comparando la
salida de la herramienta MCP con la del caso de uso compartido.

**Acceptance Scenarios**:

1. **Given** un almacén con una coincidencia, **When** se busca por similitud, **Then** cada
   elemento expone identificador, título, componente, estado, similitud coseno y fragmento.
2. **Given** una consulta vacía o de solo espacios, **When** se busca, **Then** se rechaza con un
   error de validación sobre `query`.
3. **Given** un límite menor que 1 o mayor que 25, **When** se busca, **Then** se rechaza con un
   error de validación sobre `limit`.
4. **Given** un servicio sin almacén vectorial, **When** se busca, **Then** la operación falla de
   forma explícita en lugar de devolver una búsqueda textual.
5. **Given** el cliente LLM, **When** invoca la herramienta de búsqueda, **Then** recibe el total y
   los mismos campos que el caso de uso compartido, y la herramienta figura como solo lectura.

---

### User Story 4 - Componer el detector según la configuración (Priority: P2)

Como responsable de la plataforma, quiero que el punto de composición elija el detector adecuado
según el motor y las credenciales, para no exigir servicios externos en desarrollo ni en pruebas.

**Why this priority**: Es la garantía de que la suite y el modo SQLite siguen siendo deterministas
y sin red, mientras que producción puede habilitar la semántica sin cambiar código.

**Independent Test**: Se puede probar por completo componiendo el servicio con distintas
combinaciones de `DATABASE_URL` y credencial, sin abrir conexión.

**Acceptance Scenarios**:

1. **Given** un almacén SQLite, **When** se compone el servicio, **Then** usa el detector
   heurístico y no habilita el almacén vectorial.
2. **Given** PostgreSQL y credencial de Gemini, **When** se compone el servicio, **Then** conecta
   el almacén vectorial y el detector con verificación por LLM sin abrir conexión al construirse.
3. **Given** PostgreSQL sin credencial de Gemini, **When** se compone el servicio, **Then** usa el
   detector heurístico y deja el almacén vectorial desactivado.

---

### Edge Cases

- ¿Qué pasa si el modelo devuelve un identificador que no estaba entre los candidatos? Se descarta:
  la evidencia manda sobre la respuesta del modelo.
- ¿Qué pasa si el modelo no justifica la decisión? Se conserva un rationale por defecto y la
  decisión confirmada.
- ¿Qué pasa si el almacén falla justo después de persistir el incidente? El registro ya está
  confirmado; la indexación se pierde y solo queda el aviso en `stderr`.
- ¿Qué pasa con el primer incidente de un almacén? No hay candidatos: cortocircuito sin costo.
- ¿Qué pasa si el incidente ya existe? El conflicto se detecta antes de cualquier llamada al
  detector o al almacén vectorial.
- ¿Se consultan incidentes resueltos al detectar duplicados? No: la recuperación restringe a
  estados activos. La búsqueda sí puede incluirlos si se pide explícitamente.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: La detección de duplicados MUST implementarse tras el puerto `DuplicateDetectorPort`;
  el caso de uso MUST NOT conocer el grafo, el modelo ni el almacén vectorial.
- **FR-002**: El detector heurístico MUST reproducir exactamente la consulta determinista por
  `duplicate_group_key`, excluyendo el propio incidente y los estados resueltos.
- **FR-003**: El detector con grafo MUST recuperar como máximo cinco candidatos abiertos con
  similitud mínima de 0,50, excluyendo el incidente evaluado.
- **FR-004**: Sin candidatos, la detección MUST terminar sin invocar al modelo y reportar
  `semantic_short_circuit`.
- **FR-005**: Con candidatos, la detección MUST pedir al modelo una salida estructurada y MUST
  descartar identificadores que no pertenezcan a los candidatos recuperados.
- **FR-006**: Ante error del almacén vectorial, timeout, excepción del modelo o falta de
  credencial, la detección MUST degradar al heurístico y reportar `heuristic_fallback`, sin
  propagar la excepción al registro.
- **FR-007**: El registro de un incidente MUST indexarlo cuando haya almacén semántico y MUST NOT
  abortarse si la indexación falla; el aviso va a `stderr`.
- **FR-008**: El payload de creación MUST conservar sus claves y el significado de `is_duplicate`
  y `duplicate_of`.
- **FR-009**: La búsqueda por similitud MUST validar `query` no vacía y `limit` entre 1 y 25, y
  MUST fallar con un error de configuración cuando no haya almacén vectorial.
- **FR-010**: El cliente LLM MUST poder invocar la búsqueda como herramienta de solo lectura y
  recibir el total junto con los seis campos de cada coincidencia.
- **FR-011**: El punto de composición MUST elegir el detector con LLM solo con PostgreSQL vectorial
  y credencial presente; en cualquier otro caso MUST usar el heurístico.
- **FR-012**: Toda falla anticipada por MCP MUST llegar con un prefijo estable
  (`invalid_argument`, `configuration`, `storage_unavailable`, `internal_error`).

### Requisitos No Funcionales (RNF)

- **RNF-001**: Aislamiento de pruebas — la suite MUST pasar sin red, sin credenciales, sin daemon
  Docker y sin PostgreSQL: repositorio `:memory:` y dobles del almacén y del modelo.
- **RNF-002**: Fronteras estáticas — dominio y aplicación MUST seguir sin importar `langgraph`,
  `langchain_*`, `pgvector` ni `pydantic`; los frameworks del detector viven solo en outbound y se
  declaran en la prueba de arquitectura.
- **RNF-003**: Paridad de contrato — la salida de la herramienta de búsqueda MUST coincidir campo a
  campo con la del caso de uso compartido.
- **RNF-004**: Determinismo por defecto — sin credencial o con SQLite, la creación MUST producir el
  mismo aviso de duplicados que antes del hito.
- **RNF-005**: Costo acotado — el modelo MUST invocarse como máximo una vez por registro y solo si
  hay candidatos.

### Key Entities

- **Candidato semántico**: incidente abierto recuperado por similitud, con su puntuación coseno y
  un fragmento del reporte.
- **Veredicto del modelo**: subconjunto de candidatos confirmados como duplicados y su
  justificación en lenguaje natural.
- **Resultado de detección**: decisión de duplicado, identificadores confirmados, estrategia
  aplicada, justificación y evidencia considerada.
- **Estrategia**: nombre estable del camino que produjo la decisión
  (`heuristic`, `semantic_short_circuit`, `semantic_llm_verification`, `heuristic_fallback`).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: El 100 % de los registros con un equivalente abierto reporta `is_duplicate` y
  `duplicate_of` con el mismo contenido que el comportamiento anterior cuando no hay detector con
  LLM.
- **SC-002**: El 100 % de las detecciones sin candidatos responde sin invocar al modelo.
- **SC-003**: El 100 % de los fallos del almacén o del modelo termina en una decisión heurística,
  con el incidente persistido y sin excepción hacia el cliente.
- **SC-004**: El 100 % de las búsquedas por MCP devuelve los seis campos por coincidencia y un
  error identificable ante consulta vacía, límite inválido o almacén no configurado.
- **SC-005**: La suite completa pasa sin red, sin credenciales y sin PostgreSQL.

## Assumptions

- ADR-006 respalda el almacén vectorial y ADR-007 el grafo con verificación por LLM.
- El modo por defecto (SQLite `:memory:`) sigue siendo determinista y sin servicios externos.
- La indexación es un efecto secundario recuperable: no hay reindexación masiva en este hito.
- El modelo de chat es `GEMINI_MODEL` (default `gemini-3.5-flash-lite`); el de embeddings es
  `GEMINI_EMBEDDING_MODEL` (default `gemini-embedding-001`).
- Fuera de alcance: reindexación histórica, métricas de calidad del modelo y detección contra
  incidentes resueltos.

## Trazabilidad escenario → prueba

| Escenario | Prueba de aceptación |
| :--- | :--- |
| US1-esc1 | `tests/test_bdd_semantic_duplicates.py::test_bdd_creacion_con_detector_inyectado_usa_su_veredicto` |
| US1-esc2 | `tests/test_bdd_semantic_duplicates.py::test_bdd_creacion_sin_detector_conserva_el_comportamiento_anterior` |
| US1-esc3 | `tests/test_bdd_semantic_duplicates.py::test_bdd_creacion_indexa_el_incidente_tras_persistirlo` |
| US1-esc4 | `tests/test_bdd_semantic_duplicates.py::test_bdd_fallo_de_indexacion_no_aborta_el_registro` |
| US2-esc1 | `tests/test_langgraph_duplicate_detector.py::test_sin_candidatos_cortocircuita_sin_llamar_al_modelo` |
| US2-esc2 | `tests/test_langgraph_duplicate_detector.py::test_verificacion_del_modelo_conserva_solo_candidatos_reales` |
| US2-esc3 | `tests/test_langgraph_duplicate_detector.py::test_verificacion_que_rechaza_todos_no_marca_duplicado` |
| US2-esc4 | `tests/test_langgraph_duplicate_detector.py::test_error_del_almacen_semantico_degrada_al_heuristico` |
| US2-esc5 | `tests/test_langgraph_duplicate_detector.py::test_error_del_modelo_degrada_al_heuristico` |
| US2-esc5 (sin clave) | `tests/test_langgraph_duplicate_detector.py::test_sin_gemini_api_key_degrada_al_heuristico` |
| US3-esc1 | `tests/test_bdd_semantic_duplicates.py::test_bdd_busqueda_semantica_devuelve_los_campos_del_contrato` |
| US3-esc2 | `tests/test_bdd_semantic_duplicates.py::test_bdd_busqueda_semantica_rechaza_query_vacia` |
| US3-esc3 | `tests/test_bdd_semantic_duplicates.py::test_bdd_busqueda_semantica_rechaza_limite_fuera_de_rango` |
| US3-esc4 | `tests/test_bdd_semantic_duplicates.py::test_bdd_busqueda_semantica_sin_almacen_no_se_degrada` |
| US3-esc5 | `tests/test_bdd_mcp_server.py::test_bdd_mcp_search_similar_paridad_con_el_servicio` |
| US3-esc5 (descubrimiento) | `tests/test_bdd_mcp_server.py::test_bdd_mcp_expone_las_siete_herramientas` |
| US3-esc5 (errores) | `tests/test_bdd_mcp_server.py::test_bdd_mcp_search_similar_query_vacia` y `test_bdd_mcp_search_similar_sin_almacen` |
| US4-esc1 | `tests/test_bdd_semantic_duplicates.py::test_bdd_factory_sqlite_compone_detector_heuristico` |
| US4-esc2 | `tests/test_bdd_semantic_duplicates.py::test_bdd_factory_postgres_con_clave_compone_el_grafo` |
| US4-esc3 | `tests/test_bdd_semantic_duplicates.py::test_bdd_factory_postgres_sin_clave_compone_detector_heuristico` |

Pruebas unitarias complementarias: `tests/test_langgraph_duplicate_detector.py`
(`test_heuristico_encuentra_duplicados_abiertos_y_excluye_el_propio`,
`test_heuristico_sin_coincidencias_no_marca_duplicado`) y
`tests/test_bdd_semantic_duplicates.py::test_bdd_creacion_con_grafo_degrada_si_falla_el_almacen`.
