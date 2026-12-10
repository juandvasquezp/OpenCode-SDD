# Feature Specification: Suite de evaluación del agente de triaje (H008)

**Feature Branch**: `008-triage-agent-evals`

**Created**: 2026-12-10

**Status**: Draft

**Input**: User description: "Queremos evaluar cuantitativamente el desempeño del Agente de
Triaje (`LangGraphTriageAgent`) frente al motor determinista por reglas
(`RuleBasedTriageClassifier`) sobre los incidentes representativos del sistema, midiendo
exactitud de severidad, exactitud de equipo, cumplimiento del contrato/estrategia y calidad de la
justificación técnica con un juez LLM en nuestro servidor local de MLflow."

**Hito**: H008 — Evaluación sistemática de agentes (*graders & evals*) (`docs/ROADMAP.md`)

**Decisión de respaldo**: ADR-009 — Plataforma de evaluación de agentes con MLflow 3 autohospedado
(`docs/adr/009-plataforma-evaluacion-agentes-mlflow.md`). Evalúa los agentes de ADR-007 (duplicados)
y ADR-008 (triaje) sobre la memoria semántica de ADR-006 y la infraestructura de contenedores de
ADR-004.

## Clarifications

### Session 2026-12-10

- Q: ¿Qué llaves lleva cada caso dorado y qué devuelve la función de predicción? → A: Cada caso
  declara `inputs` con `incident_id`, `title` y `raw_text` (el título queda como contexto para el
  juez; el clasificador solo consume identificador y texto), y `expectations` con `severity`,
  `recommended_team`, `expected_agent_strategy` y `notes`. La función de predicción devuelve el
  contrato estructurado completo: `severity`, `component`, `recommended_team`,
  `duplicate_group_key`, `rationale`, `strategy` y `similar_incident_ids`.
- Q: ¿Cómo se etiqueta la corrida del baseline si el clasificador de reglas no acepta un nombre de
  estrategia personalizado? → A: La corrida se nombra `triage_rules_baseline` y usa el
  clasificador de reglas en su modo por defecto (estrategia `heuristic`), sin modificar `src/`:
  el evaluador de contrato y estrategia exige `langgraph_agent` en todos los casos, así que el
  baseline puntúa `no` en esa métrica por diseño — es exactamente la detección de "baseline
  heurístico" que exige el hito, y la degradación a `heuristic_fallback` se distingue en el
  `rationale` del veredicto.
- Q: ¿El juez evalúa ambas corridas o solo la del agente? → A: Ambas: las dos corridas usan la
  misma lista de evaluadores (deterministas + juez), como en la suite de duplicados; el juez
  audita también la justificación determinista del baseline.
- Q: ¿Cómo se protege la cuota del proveedor durante la corrida en vivo? → A: Con el mismo patrón
  de la suite de duplicados: limitación de tasa de evaluadores (`MLFLOW_GENAI_EVAL_SCORER_RATE_LIMIT`),
  auto-tracing deshabilitado para que los veredictos queden en las trazas correctas, y
  `--skip-judge` para corridas rápidas solo deterministas.
- Q: ¿Qué caso nuevo de borde entra al corpus dorado? → A: `TRIAGE-10`: controlador Ingress de
  Kubernetes en producción con timeouts frecuentes en el 35 % de las peticiones hacia
  microservicios internos → P1, `Platform-SRE`; completa la cobertura de severidades y equipos
  junto a los nueve casos heredados de las semanas 1 a 3.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Un corpus dorado representativo del sistema (Priority: P1)

Como ingeniera de plataforma, quiero un conjunto dorado de diez incidentes representativos con
sus severidades y equipos esperados —reutilizando los casos trabajados en las semanas 1 a 3 más
un caso nuevo de borde—, para que toda comparación entre clasificadores se mida siempre sobre los
mismos casos con la misma etiqueta.

**Why this priority**: Sin casos etiquetados no hay evaluación: el corpus dorado es el contrato
compartido contra el que se miden el motor de reglas y el agente.

**Independent Test**: Se puede probar por completo validando la estructura del conjunto dorado:
diez casos, cada uno con identificador, texto del reporte y etiquetas esperadas, cubriendo las
cuatro severidades (P0–P3) y los cuatro equipos válidos.

**Acceptance Scenarios**:

1. **Given** el conjunto dorado de triaje con diez casos etiquetados, **When** se valida su
   estructura, **Then** cada caso declara identificador, texto del reporte, severidad esperada,
   equipo esperado y estrategia de agente esperada, y la cobertura incluye las cuatro severidades
   (P0–P3) y los cuatro equipos válidos del vocabulario cerrado.

---

### User Story 2 - Medir exactitud de severidad y equipo caso por caso (Priority: P1)

Como responsable de guardia, quiero saber en qué proporción cada clasificador acierta la
severidad y el equipo recomendado de cada incidente, para decidir con evidencia si el agente
supera al motor de reglas.

**Why this priority**: La exactitud de severidad y equipo es la métrica dura del triaje: una
justificación bonito con severidad equivocada sigue siendo un error de enrutamiento.

**Independent Test**: Se puede probar por completo con salidas conocidas: un veredicto exacto
puntúa y una divergencia entre lo obtenido y lo esperado no puntúa, tanto para severidad como
para equipo.

**Acceptance Scenarios**:

1. **Given** una clasificación cuya severidad coincide con la esperada, **When** se evalúa la
   exactitud de severidad, **Then** el veredicto del evaluador es positivo.
2. **Given** una clasificación cuya severidad difiere de la esperada, **When** se evalúa la
   exactitud de severidad, **Then** el veredicto del evaluador es negativo.
3. **Given** una clasificación cuyo equipo recomendado coincide con el esperado, **When** se
   evalúa la exactitud de equipo, **Then** el veredicto del evaluador es positivo.
4. **Given** una clasificación cuyo equipo recomendado difiere del esperado, **When** se evalúa
   la exactitud de equipo, **Then** el veredicto del evaluador es negativo.

---

### User Story 3 - Detectar salidas fuera de contrato y degradaciones silenciosas (Priority: P1)

Como ingeniera de plataforma, quiero que la evaluación castigue cualquier clasificación que viole
el vocabulario cerrado del dominio o que declare haber usado el respaldo determinista en lugar del
agente, para que una corrida del agente no pueda "ganar" degradándose.

**Why this priority**: El contrato del agente exige estrategia agéntica y literales válidos: sin
este control, una degradación silenciosa parecería un resultado exitoso.

**Independent Test**: Se puede probar por completo con salidas sintéticas: una salida con
severidad o equipo fuera del vocabulario, o con estrategia de respaldo en lugar de agéntica,
recibe veredicto negativo; una salida dentro del contrato, veredicto positivo.

**Acceptance Scenarios**:

1. **Given** una clasificación con severidad o equipo fuera de los literales permitidos del
   dominio, **When** se evalúa el cumplimiento de contrato y estrategia, **Then** el veredicto
   del evaluador es negativo.
2. **Given** una clasificación que declara haber usado el respaldo determinista
   (`heuristic_fallback`) en la corrida del agente, **When** se evalúa el cumplimiento de
   contrato y estrategia, **Then** el veredicto del evaluador es negativo, porque la corrida
   exige estrategia agéntica (`langgraph_agent`).
3. **Given** una clasificación dentro del vocabulario cerrado y con la estrategia agéntica
   esperada, **When** se evalúa el cumplimiento de contrato y estrategia, **Then** el veredicto
   del evaluador es positivo.

---

### User Story 4 - Juzgar la calidad de la justificación técnica (Priority: P2)

Como responsable de guardia, quiero que un juez LLM —distinto del modelo del agente y
configurable— evalúe si la justificación de cada clasificación está fundamentada en el reporte y
sus antecedentes, sin alucinaciones y coherente con la severidad y el equipo elegidos, para medir
lo que las métricas exactas no ven.

**Why this priority**: La calidad de la justificación es lo que hace confiable una clasificación
agéntica en operación; sin juez, solo mediríamos aciertos, no argumentos.

**Independent Test**: Se puede probar por completo sin red: la construcción del juez declara su
nombre, su modelo parametrizado con el formato `gemini:/<modelo>` y su tipo de veredicto binario
(`yes`/`no`), sin invocar al proveedor.

**Acceptance Scenarios**:

1. **Given** la variable de entorno del modelo juez configurada, **When** se construye el juez de
   calidad de justificación, **Then** el juez queda definido con el modelo en formato
   `gemini:/<modelo>`, veredicto binario (`yes`/`no`) y generación de justificación previa al
   veredicto, sin realizar ninguna llamada de red durante su construcción.
2. **Given** una corrida rápida que omite al juez, **When** se solicita la evaluación solo con
   los evaluadores deterministas, **Then** la corrida se completa sin invocar al modelo juez.

---

### User Story 5 - Corrida comparativa reproducible en la plataforma (Priority: P2)

Como ingeniera de plataforma, quiero ejecutar en una sola corrida la comparación del motor
determinista contra el agente sobre el corpus dorado, con resultados trazables en el
experimento del servidor de evaluación local, para comparar métrica por métrica sin manipular
planillas.

**Why this priority**: La comparación lado a lado en la plataforma es el producto del hito: sin
ella, las métricas son números sueltos sin historia ni trazabilidad.

**Independent Test**: Se puede probar por completo sin tocar el código del núcleo: la corrida
prepara su propio entorno aislado de evaluación, ejecuta las dos corridas nombradas y registra
las métricas agregadas de cada una en el experimento correspondiente.

**Acceptance Scenarios**:

1. **Given** el entorno de evaluación aislado con el corpus canónico sembrado, **When** se
   ejecuta la evaluación comparativa de triaje, **Then** se registran dos corridas nombradas —
   la del motor determinista y la del agente— en el experimento de triaje del servidor de
   evaluación, cada una con sus métricas agregadas por evaluador.
2. **Given** el código del núcleo hexagonal y la base de datos operativa, **When** se ejecuta la
   evaluación comparativa, **Then** ningún archivo del núcleo se modifica y la base operativa no
   se consulta ni se altera: la evaluación ocurre íntegramente contra el entorno aislado del
   perfil de evaluación.

---

### Edge Cases

- ¿Qué pasa si el modelo juez no tiene variable configurada? El juez usa el modelo por defecto
  (`gemini-2.5-flash`) y la corrida no falla por ello.
- ¿Qué pasa si la cuota del proveedor se agota a mitad de corrida? Los evaluadores deterministas
  siguen puntuando; el juez reporta error de evaluador y la corrida no se aborta.
- ¿Qué pasa si el agente se degrada al respaldo determinista durante la corrida? El evaluador de
  contrato y estrategia lo castiga caso por caso: la degradación es visible, no silenciosa.
- ¿Qué pasa si el servidor de evaluación no está disponible? La corrida falla con un error
  explícito antes de sembrar o evaluar; las pruebas offline no lo requieren.
- ¿Qué pasa si el corpus dorado contiene un literal fuera del vocabulario? La validación
  estructural de las pruebas lo detecta y la suite falla antes de ejecutar cualquier corrida.
- ¿Cambian los contratos del núcleo? No: la suite vive fuera del núcleo hexagonal y no añade
  campos ni comportamientos a los canales.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: El conjunto dorado (`evals/datasets/triage_golden.json`) MUST contener exactamente
  diez casos etiquetados con identificadores `TRIAGE-01` a `TRIAGE-10`, cada uno con
  `inputs` (identificador del incidente, título y texto del reporte) y `expectations` (severidad
  esperada, equipo esperado y estrategia de agente esperada), reutilizando los incidentes
  representativos de las semanas 1 a 3 más un caso nuevo de borde de plataforma.
- **FR-002**: El evaluador `severity_exact_match` MUST verificar que la severidad obtenida
  coincida exactamente con la severidad esperada del caso.
- **FR-003**: El evaluador `team_exact_match` MUST verificar que el equipo recomendado obtenido
  coincida exactamente con el equipo esperado del caso.
- **FR-004**: El evaluador `domain_contract_and_strategy` MUST validar que la severidad y el
  equipo obtenidos pertenezcan a los literales permitidos del dominio (P0–P3 y los cuatro
  equipos válidos) y que la estrategia obtenida coincida con la estrategia de agente esperada
  (`langgraph_agent`), detectando tanto la ejecución del motor heurístico como degradaciones a
  `heuristic_fallback`.
- **FR-005**: El juez `triage_rationale_quality` MUST construirse con el modelo parametrizado por
  `GEMINI_JUDGE_MODEL` (por defecto `gemini-2.5-flash`) en formato `gemini:/<modelo>`, veredicto
  binario (`yes`/`no`) y generación de justificación previa al veredicto, y MUST evaluar si la
  justificación está fundamentada exclusivamente en el reporte y sus antecedentes recuperados,
  evita alucinaciones y justifica coherentemente la severidad y el equipo elegidos.
- **FR-006**: El runner (`evals/run_triage_eval.py`) MUST conectar con el servidor de evaluación
  (`MLFLOW_TRACKING_URI`), seleccionar el experimento `incidentops-triage-evals`, preparar el
  entorno aislado con `prepare_eval_environment()` de `evals/seed_corpus.py` y ejecutar dos
  corridas nombradas: `triage_rules_baseline` (motor determinista en su modo por defecto,
  estrategia `heuristic`) y `triage_langgraph_agent` (agente conectado al almacén semántico del
  entorno aislado).
- **FR-007**: El runner MUST soportar `--skip-judge` para una ejecución rápida solo con los
  evaluadores deterministas, sin llamadas al modelo juez.
- **FR-008**: La suite MUST ejecutarse sin modificar ningún archivo dentro de `src/` y sin
  consultar ni alterar la base de datos operativa: todo ocurre contra el entorno aislado del
  perfil de evaluación (`db-eval`).
- **FR-009**: Las pruebas de la suite (`tests/test_week4_triage_evals.py`) MUST ser 100 % offline:
  sin red, sin credenciales, sin daemon Docker y sin servidor de evaluación, usando dobles para
  el proveedor y el almacén.

### Requisitos No Funcionales (RNF)

- **RNF-001**: Aislamiento del núcleo — `mlflow` MUST seguir vetado por Ruff (`TID251`) en
  `src/domain/`, `src/application/` y `src/adapters/inbound/`; todo código de evaluación vive en
  `evals/` (constitución §VI, ADR-009).
- **RNF-002**: Juez desacoplado — el modelo juez (`GEMINI_JUDGE_MODEL`) MUST ser configurable de
  forma independiente del modelo del agente (`GEMINI_MODEL`) para mitigar la auto-preferencia.
- **RNF-003**: Trazabilidad — cada corrida nombrada MUST registrar parámetros (clasificador,
  juez activo, tamaño del corpus) y métricas agregadas por evaluador, comparables en la UI del
  servidor de evaluación.
- **RNF-004**: Paridad con la suite de duplicados — la suite de triaje MUST seguir los mismos
  patrones de la suite de evaluación de duplicados de la práctica guiada (dataset dorado,
  evaluadores, runner con corridas nombradas, pruebas offline).

### Key Entities

- **Caso dorado de triaje**: incidente representativo con texto del reporte y etiquetas esperadas
  (severidad, equipo, estrategia de agente) contra el que se mide a los clasificadores.
- **Veredicto de evaluador**: puntuación determinista (`0`/`1`) o de juez (`yes`/`no`) emitida
  sobre la salida de un clasificador para un caso dorado.
- **Corrida nombrada**: ejecución completa de un clasificador sobre el corpus dorado, con
  identidad estable (`triage_rules_baseline`, `triage_langgraph_agent`) y métricas agregadas en
  el experimento `incidentops-triage-evals`.
- **Entorno aislado de evaluación**: base de datos dedicada del perfil `eval` con el corpus
  canónico sembrado y su índice semántico, independiente de la base operativa.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: El 100 % de los diez casos dorados valida su estructura y cobertura: cuatro
  severidades (P0–P3) y los cuatro equipos válidos presentes.
- **SC-002**: Los evaluadores deterministas puntúan positivo ante coincidencia exacta y negativo
  ante divergencia, en el 100 % de los casos sintéticos de las pruebas.
- **SC-003**: El evaluador de contrato y estrategia detecta el 100 % de las salidas fuera de
  vocabulario y de las degradaciones a `heuristic_fallback` en las pruebas.
- **SC-004**: La suite completa de pruebas pasa 100 % offline junto con todas las pruebas
  heredadas, y la verificación estática cruza `src/`, `evals/` y `tests/` sin hallazgos.
- **SC-005**: Las dos corridas nombradas quedan registradas en el experimento
  `incidentops-triage-evals` con sus cuatro métricas agregadas, comparables en la UI del
  servidor de evaluación local.

## Assumptions

- ADR-009 respalda la decisión estructural; la constitución (v1.3.0, Principio VI) fija que la
  evaluación vive en `evals/`, usa contenedores dedicados del perfil `eval` y se audita contra
  juicio humano.
- La infraestructura del perfil `eval` (`db-eval` con pgvector en 5433, `mlflow` en 5000), la
  dependencia `mlflow`, el corpus semilla (`evals/seed_corpus.py`) y la suite de duplicados de la
  práctica guiada ya existen y no se modifican en este hito salvo lo que la suite de triaje
  reutiliza.
- El agente de triaje (`LangGraphTriageAgent`) y su respaldo determinista son los construidos en
  la Semana 3 (ADR-008); el motor de reglas del dominio es el baseline.
- Las etiquetas esperadas del corpus dorado provienen de las salidas canónicas de las semanas 1 a
  3 y del caso de borde nuevo definido en este hito.
- Fuera de alcance: reentrenar o modificar el agente, optimizar prompts, evaluación de la suite
  de duplicados (ya cubierta) y despliegue de la plataforma fuera del perfil `eval`.
