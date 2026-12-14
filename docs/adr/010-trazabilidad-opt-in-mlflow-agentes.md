# ADR-010: Trazabilidad opt-in de los agentes con MLflow en la capa de salida
- **Estado**: Aceptado
- **Fecha**: 2026-12-14
- **Autor(es)**: Equipo de Plataforma / Ingeniería IncidentOps
---
## 1. Contexto y Problema
Los agentes LangGraph son caminos de producción (ADR-007, ADR-008) y ya tienen plataforma de
evaluación (ADR-009), pero en una petición real —REST, CLI o MCP— es imposible auditar qué
recuperó el agente, qué le pidió al modelo ni por qué decidió: el riesgo de **Repudiation** del
threat model de la Semana 5. Además, la traza que `mlflow.genai.evaluate()` registra por defecto
es de caja negra: un único span plano `predict_fn` con la entrada y la salida final, sin el árbol
interno de nodos LangGraph ni las llamadas exactas al LLM. Para un incidente clasificado o
silenciado de forma incorrecta, esa traza no permite reconstruir la decisión.

La decisión es estructural: fija en qué capa vive la instrumentación de observabilidad, qué
puede importar cada capa y cómo se activa en runtime sin romper las restricciones vigentes: el
dominio y la aplicación permanecen puros (ADR-003), `mlflow` sigue vetado por `TID251` fuera de
`evals/` (ADR-009) y la suite de pruebas debe seguir pasando 100% offline sin red ni credenciales
(constitución §V).

## 2. Opciones Consideradas
1. **Opción A — Instrumentación opt-in centralizada en `src/adapters/outbound/`**:
- *Ventajas*: un único módulo de observabilidad (`observability.py`) cableado en el punto de
  composición (`factory`) y en los constructores de ambos agentes; con la bandera apagada es un
  `no-op` que ni siquiera importa `mlflow`; con la bandera activa, `mlflow.langchain.autolog()`
  captura el árbol de spans interno y `record_trace_attributes()` adjunta metadatos propios
  (`guardrail.*`) al span activo; los evals que instancian agentes directamente quedan
  instrumentados sin cambios.
- *Desventajas*: añade una dependencia más a la capa de salida; el autolog puede generar trazas
  competidoras con el span `predict_fn` de los evals; el estado de configuración (autolog una
  sola vez por proceso) es global al módulo.
2. **Opción B — Instrumentar cada adaptador primario (REST/CLI/MCP) en la frontera inbound**:
- *Ventajas*: la traza nace en el borde del sistema y puede etiquetar el transporte de origen.
- *Desventajas*: triplica el código de instrumentación; obliga a permitir `mlflow` en
  `src/adapters/inbound/`, relajando `TID251` justo donde el threat model exige mínimo
  privilegio; no cubre los evals, que instancian los agentes directamente.
3. **Opción C — Mantener el status quo: trazas solo dentro de los evals (caja negra)**:
- *Ventajas*: cero cambios en `src/`.
- *Desventajas*: perpetúa el riesgo de Repudiation en peticiones reales y deja la auditoría de
  seguridad (qué candidato envenenado entró al prompt) sin evidencia verificable.

## 3. Decisión Arquitectónica
Se adopta la **Opción A**. La instrumentación vive exclusivamente en
`src/adapters/outbound/observability.py` detrás de la bandera `MLFLOW_TRACING_ENABLED`
(apagada por defecto): `is_mlflow_tracing_enabled()` lee la bandera,
`configure_mlflow_tracing()` conecta el tracking server y habilita
`mlflow.langchain.autolog(log_traces=True, silent=True)` una sola vez por proceso (idempotente,
`no-op` barato con la bandera en `false`), y `record_trace_attributes()` adjunta atributos al
span activo sin lanzar errores si no existe. La conexión se realiza en
`create_incident_service()` y al inicio de los constructores de ambos agentes, de modo que la
activación es un cambio de entorno, no de código. `mlflow` queda confinado a la capa de salida:
`TID251` lo sigue vetando en dominio, aplicación e inbound, y la prueba de arquitectura lo
autoriza como driver de salida junto a `langgraph` o `psycopg`.

## 4. Consecuencias y Trade-offs
- **Positivas**: auditoría de caja blanca tanto en evals como en peticiones reales de REST, CLI
  y MCP; evidencia anti-Repudiation verificable (atributos `guardrail.injection_detected`,
  `guardrail.flags`, `guardrail.candidate_ids` en los spans de decisión); activación puramente
  operativa por entorno; la suite offline y la CI no se ven afectadas porque el default es no
  emitir trazas.
- **Negativas / Trade-offs**: la capa de salida gana una dependencia de `mlflow` (import
  perezoso, solo en el camino instrumentado); con el autolog activo los evals registran el árbol
  LangGraph además del span `predict_fn`, lo que duplica trazas y exige filtrar por nombre al
  inspeccionar; el flag de autolog es estado global de proceso, aceptado a cambio de la
  idempotencia; la trazas solo existen si el operador opta por ellas y configura el servidor
  MLflow, por lo que un despliegue sin la bandera queda de nuevo sin evidencia.
