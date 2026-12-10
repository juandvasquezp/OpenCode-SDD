# Research: Suite de evaluación del agente de triaje

**Feature**: `specs/008-triage-agent-evals` | **Fecha**: 2026-12-10

Decisiones técnicas de la Fase 0, cada una con su racional y las alternativas descartadas.

## 1. Contrato de predicción para `mlflow.genai.evaluate`

- **Decision**: `predict_fn(incident_id, title, raw_text)` invoca
  `classifier.classify(incident_id, raw_text)` y devuelve el contrato estructurado completo:
  `severity`, `component`, `recommended_team`, `duplicate_group_key`, `rationale`, `strategy` y
  `similar_incident_ids` (lista, no tupla).
- **Rationale**: `mlflow.genai.evaluate` invoca `predict_fn(**inputs)`, por lo que las llaves del
  golden dataset deben coincidir exactamente con los parámetros de la función (lección de la
  suite de duplicados). `title` viaja en `inputs` como contexto para el juez —que recibe
  `inputs`, `outputs` y `expectations`— aunque el clasificador solo consuma identificador y
  texto, igual que el contrato del puerto `TriageClassifierPort`.
- **Alternativas consideradas**: pasar solo `incident_id` y `raw_text` (privaría al juez del
  título, que resume el incidente); concatenar título al texto (alteraría la entrada real del
  clasificador y contaminaría la medición).

## 2. Estrategia del baseline sin tocar `src/`

- **Decision**: la corrida `triage_rules_baseline` usa `RuleBasedTriageClassifier()` en su modo
  por defecto (estrategia `heuristic`). El scorer de contrato exige `langgraph_agent` en todos
  los casos, así que el baseline puntúa `no` en esa métrica por diseño.
- **Rationale**: el constructor real no acepta un nombre de estrategia personalizado
  (`fallback_mode: bool`); añadirlo exigiría modificar `src/`, prohibido por FR-008. La
  "detección del baseline heurístico" que exige el hito ya ocurre: el veredicto `no` con
  `strategy="heuristic"` se distingue en el `rationale` del veredicto de la degradación
  (`heuristic_fallback`), que es la que revela un fallo real del agente.
- **Alternativas consideradas**: envolver el clasificador para reetiquetar la estrategia
  (falsearía el contrato observable); modificar el adaptador (viola FR-008 y la constitución §VI).

## 3. Diseño de `domain_contract_and_strategy`

- **Decision**: un único `@scorer` que valida (a) `severity` en `P0`–`P3`, (b)
  `recommended_team` en los cuatro equipos válidos y (c) `strategy ==
  expectations["expected_agent_strategy"]` (`langgraph_agent`). El `rationale` del veredicto
  distingue las tres causas de fallo: literal fuera de vocabulario, baseline heurístico y
  degradación a `heuristic_fallback`.
- **Rationale**: los literales válidos se importan del dominio (`SeverityLevel`,
  `VALID_TEAMS`) — única fuente de verdad, sin duplicar vocabularios en `evals/`. Un solo
  veredicto por caso mantiene la métrica `domain_contract_and_strategy/mean` interpretable
  (1.0 = contrato pleno del agente).
- **Alternativas consideradas**: tres scorers separados (multiplicaría métricas y ruido en la
  UI); validar también `component`/`duplicate_group_key` (fuera del alcance fijado por el hito:
  severidad, equipo, contrato/estrategia).

## 4. Juez LLM de la justificación

- **Decision**: `build_triage_rationale_judge(judge_model=None)` con
  `make_judge(name="triage_rationale_quality", model=f"gemini:/{model_name}",
  feedback_value_type=Literal["yes", "no"], generate_rationale_first=True)`, modelo de
  `GEMINI_JUDGE_MODEL` (default `gemini-2.5-flash`) y `aggregations=["mean"]` fijado tras la
  construcción (paridad con los scorers `@scorer`; `make_judge` deja la lista vacía y MLflow no
  agrega la métrica).
- **Rationale**: replica el patrón probado de `build_dedup_rationale_judge`: juez separado del
  modelo del agente (mitiga auto-preferencia), razonamiento previo al veredicto (mitiga sesgo de
  verbosidad), rúbrica explícita de fundamentación en `inputs` y similares recuperados, ausencia
  de alucinaciones y coherencia con severidad y equipo elegidos. La construcción es pura: cero
  llamadas de red, verificable offline.
- **Alternativas consideradas**: juez con escala Likert (el hito exige binario yes/no para la
  matriz de confusión humano-vs-juez); reutilizar el juez de duplicados (su rúbrica audita
  decisiones de duplicado, no clasificación de severidad/equipo).

## 5. Runner comparativo y protección de cuota

- **Decision**: `run_triage_eval.py` replica `run_dedup_eval.py`: `mlflow.set_tracking_uri` +
  `set_experiment("incidentops-triage-evals")`, autolog de LangChain/Gemini deshabilitado (los
  assessments quedan en las trazas del caso, no en trazas competidoras del SDK),
  `MLFLOW_GENAI_EVAL_SCORER_RATE_LIMIT=0.1` por defecto (cuota compartida agente+juez),
  `prepare_eval_environment()` una sola vez, dos corridas nombradas con `log_params`
  (`classifier`, `judge_enabled`, `dataset_size`) y `--skip-judge`.
- **Rationale**: la paridad operativa con la suite de duplicados hace las dos suites
  comparables entre sí y reusa las lecciones de la práctica guiada (trazas competidoras,
  SCORER_ERROR por ráfaga de cuota).
- **Alternativas consideradas**: un runner genérico para ambas suites (acoplaría datasets y
  scorers ortogonales; el taller exige archivos separados); sembrar por corrida (rompería la
  comparabilidad: el agente debe ver exactamente el mismo índice que vio el baseline).

## 6. Casos del golden dataset y etiquetas

- **Decision**: 10 casos `TRIAGE-01..TRIAGE-10` con las etiquetas del hito: P0/Backend-Core
  (502 en gateway de pagos), P2/Security-IAM (trampa léxica "hoy mismo"), P2/Backend-Core
  (dashboard 4.5s con >10k órdenes), P3/Backend-Core (cambio estético de color), P1/Data-DBA
  (PostgreSQL 94% conexiones), P0/Security-IAM (IDOR por company_id en URL de PDF),
  P3/Platform-SRE (rotación programada de certificado TLS en staging), P0/Backend-Core
  (checkout caído sin "502"), P0/Backend-Core (cobro en carrito retail con similitud histórica)
  y P1/Platform-SRE (Ingress de Kubernetes con timeouts en 35% de peticiones — caso nuevo de
  borde).
- **Rationale**: reutiliza los incidentes representativos de las semanas 1–3 (incluidas las
  trampas léxicas que exponen las diferencias entre reglas y agente) y añade el borde de
  plataforma que completa la cobertura: las cuatro severidades (P0–P3) y los cuatro equipos.
- **Alternativas consideradas**: 10 casos nuevos (perdería la trazabilidad pedagógica con las
  salidas canónicas); incluir `component` esperado (el hito mide severidad, equipo y
  contrato/estrategia; el componente queda visible en `outputs` para el análisis).
