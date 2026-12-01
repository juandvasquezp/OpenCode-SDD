# Research: Triaje agéntico con respaldo determinista (H007)

**Fecha**: 2026-12-01 · **Spec**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md)

Las dudas técnicas se resolvieron contra el precedente estructural inmediato del propio repo:
`src/adapters/outbound/langgraph_duplicate_detector.py` (ADR-007), que ya resolvió grafo +
LLM estructurado + fallback determinista + pruebas offline para la detección de duplicados.

## R1 — Estructura del agente de clasificación

- **Decision**: `StateGraph` de tres nodos (`retrieve_similar_incidents` → `reason_triage` →
  `fallback_rule_based`) con dos aristas condicionales, estado `TypedDict` y nodos como métodos
  del adaptador; compilación única en `__init__`.
- **Rationale**: Replica el patrón ya probado y probado-por-caminos del detector de duplicados:
  transiciones explícitas, cortocircuito observable y fallback como nodo de primera clase. El
  equipo ya mantiene este estilo de grafo.
- **Alternatives considered**: (a) función de adaptador sin grafo con condicionales anidados —
  descartada por los mismos motivos que en ADR-007 (transiciones dispersas, sin punto de
  observación); (b) cadena declarativa de LangChain sin StateGraph — descartada porque oculta
  las transiciones de fallback y pierde el vocabulario de estrategias observable.

## R2 — Validación de la salida del modelo contra el vocabulario cerrado

- **Decision**: Esquema interno `pydantic` (`_TriageVerdict`) con severidad, componente, equipo,
  clave de agrupación y justificación; la traducción a `TriageResult` del dominio delega la
  validación a `__post_init__` (equipos y claves cerrados). Cualquier `ValueError` fuera de
  vocabulario se captura como `needs_fallback` y transita al nodo de reglas.
- **Rationale**: La constitución (Principio I) exige que toda clasificación falle ruidosamente
  fuera del vocabulario; reutilizar la validación del dominio evita duplicar el vocabulario en el
  adaptador y convierte la validación en el mecanismo de detección de salidas inválidas (FR-006).
- **Alternatives considered**: validar dentro del esquema pydantic con enumeraciones duplicadas —
  descartada porque replicaría el vocabulario del dominio en el adaptador (violación del Principio
  I: una sola fuente de verdad).

## R3 — Recuperación de contexto: parámetros y tolerancia a fallos

- **Decision**: Nodo dedicado `retrieve_similar_incidents` que llama a
  `IncidentSemanticSearchPort.search_similar(raw_text, limit=3, only_open=False,
  min_similarity=0.45)`; almacén semántico opcional (`None` permitido). Fallo del almacén →
  lista vacía + aviso por `stderr`, el grafo continúa hacia el modelo. Los identificadores
  recuperados se conservan en el estado y viajan al resultado aunque el modelo falle después.
- **Rationale**: FR-004/FR-005 del spec y clarificación de sesión: el historial incluye resueltos
  (referencia de contexto, a diferencia de la detección de duplicados que solo considera
  abiertos); la recuperación es evidencia consultada y se conserva en el fallback (decisión del
  usuario, precedente de `candidate_ids` en ADR-007).
- **Alternatives considered**: excluir incidentes resueltos (`only_open=True`) — descartada porque
  la referencia de contexto vale precisamente por antecedentes históricos cerrados; abortar la
  clasificación si falla el almacén — descartada por FR-005.

## R4 — Estrategia del clasificador de reglas según modo

- **Decision**: `RuleBasedTriageClassifier` envuelve `classify_incident_report` y reporta
  `strategy="heuristic"` cuando se compone como clasificador por defecto (sin `GEMINI_API_KEY`) y
  `strategy="heuristic_fallback"` cuando el grafo degrada hacia él. El default del campo en el
  dominio es `"heuristic"`, así el camino sin clasificador inyectado conserva el comportamiento
  previo (RNF-004).
- **Rationale**: Tres literales estables y distinguibles: el usuario ve si la clasificación la
  produjo el agente, las reglas por defecto o las reglas como respaldo. El default del dominio
  mantiene la compatibilidad de Semana 1/2 sin tocar el motor.
- **Alternatives considered**: un único literal `heuristic` para ambos modos — descartada porque
  ocultaría las degradaciones, que son justamente lo que la operación necesita observar.

## R5 — Composición en factory y habilitación sin almacén vectorial

- **Decision**: `create_incident_service()` inyecta `LangGraphTriageAgent` cuando existe
  `GEMINI_API_KEY` (con el almacén semántico si hay PostgreSQL vectorial, `None` en caso
  contrario) y `RuleBasedTriageClassifier` cuando falta la clave. La composición del detector de
  duplicados y del resto de adaptadores no cambia.
- **Rationale**: Decisión del usuario en clarificación: basta la credencial; sin almacén
  vectorial la recuperación viene vacía y el agente clasifica solo con el texto (FR-005/FR-010).
- **Alternatives considered**: exigir PostgreSQL vectorial + clave como el detector de duplicados
  (ADR-007) — descartada por la regla explícita del requerimiento; el costo queda acotado por la
  degradación ante cualquier fallo.

## R6 — Pruebas 100% offline del camino agéntico

- **Decision**: Doble en memoria de `IncidentSemanticSearchPort` (lista de coincidencias
  configurable) y LLM falso determinista inyectado por el parámetro `llm` del agente (mismo
  mecanismo que `LangGraphDuplicateDetector`): responde con un veredicto válido, lanza excepción
  o devuelve un literal fuera de vocabulario según el caso. Sin red, sin Docker, sin
  credenciales.
- **Rationale**: RNF-001 y Principio V de la constitución; el parámetro `llm` inyectable ya
  demostró en ADR-007 que permite ejercitar todos los caminos del grafo sin proveedor real.
- **Alternatives considered**: mock del módulo `langchain_google_genai` — descartada por acoplar
  las pruebas a la API del proveedor; pruebas solo del camino determinista — descartada porque
  dejaría sin cubrir los escenarios 1–3 del spec.
