# ADR-009: Plataforma de evaluación de agentes con MLflow 3 autohospedado
- **Estado**: Aceptado
- **Fecha**: 2026-12-10
- **Autor(es)**: Equipo de Plataforma / Ingeniería IncidentOps
---
## 1. Contexto y Problema
Los agentes LangGraph ya son caminos de producción: `LangGraphDuplicateDetector` (ADR-007) decide
duplicados y `LangGraphTriageAgent` (ADR-008) clasifica severidad y equipo con respaldo
determinista. Hasta ahora su calidad solo se conoce por pruebas de aceptación puntuales; no existe
una forma sistemática y reproducible de compararlos contra sus baselines deterministas en
métricas exactas (severidad, equipo, contrato/estrategia) ni de medir la calidad de sus
justificaciones (`rationale`). Sin esa medición, mejorar un prompt o un grafo es conjetura: no hay
evidencia cuantitativa de que el agente supera al motor de reglas, ni de que el propio evaluador
LLM es confiable.

La decisión es estructural: introduce una plataforma de evaluación como infraestructura
permanente del repositorio, fija dónde vive el código de evaluación respecto al núcleo hexagonal y
qué puede importar cada capa, y añade contenedores a la orquestación. Migrar después a otra
plataforma obliga a reescribir scorers, datasets y la bitácora de resultados.

Restricciones vigentes que acotan la elección: la constitución §2 mantiene `src/domain/` y
`src/application/` puros (ADR-003), por lo que ninguna librería de evaluación puede acoplarse al
núcleo; la suite de pruebas debe seguir pasando 100% offline sin red ni credenciales (§V); el
runtime ya es reproducible en contenedores con `db` operativa (ADR-004); la evaluación necesita
corpus con embeddings pgvector (ADR-006), por lo que exige su propia base de datos sembrada sin
contaminar la operativa; y el entorno es académico/local: sin licencias pagas, sin cuentas en la
nube y con recursos de RAM acotados.

## 2. Opciones Consideradas
1. **Opción A — MLflow 3 autohospedado (`ghcr.io/mlflow/mlflow:v3.18.0`)**:
- *Ventajas*: un único contenedor liviano sobre volumen SQLite, ya compatible con el patrón de
  orquestación de ADR-004 (`profiles: ["eval"]` junto a `db-eval`); licencia Apache 2.0 sin
  restricciones de autohospedaje; SDK unificado (`mlflow.genai.evaluate()`) que cubre scorers
  deterministas (`@scorer` con `Feedback`) y jueces LLM (`make_judge`) con el proveedor `gemini:/`
  ya usado por los agentes; experimentos, corridas nombradas y comparación lado a lado en UI
  incluidos; trazabilidad de cada caso para auditar los `rationale` caso por caso.
- *Desventajas*: la UI de GenAI es más joven y menos pulida que la de plataformas especializadas;
  el backend SQLite del contenedor no escala a volumen de producción (irrelevante para el corpus
  de evaluación); el juez LLM sigue dependiendo de la cuota del proveedor; y `mlflow` es una
  dependencia nueva que debe confinarse fuera del núcleo.

2. **Opción B — LangSmith (estándar nativo del ecosistema LangChain, junto a `openevals` /
   `agentevals`)**:
- *Ventajas*: integración nativa con LangGraph (los grafos ya trazan sin configuración);
  bibliotecas de evaluación del mismo ecosistema (`openevals`, `agentevals`) con scorers listos;
  UX de referencia para comparar corridas de agentes.
- *Desventajas*: el plan gratuito existe solo en la nube (SaaS), lo que exige cuenta externa y
  envía reportes de incidentes a terceros; el autohospedaje está restringido al plan Enterprise
  pago sobre Kubernetes, inviable en un entorno académico local; y acoplaría la evaluación al
  ecosistema LangChain incluso para evaluar el baseline determinista.

3. **Opción C — Arize Phoenix**:
- *Ventajas*: un contenedor liviano basado en OpenTelemetry; observabilidad y evaluación de LLM
  consolidadas; licencia que permite uso local completo.
- *Desventajas*: licencia Elastic License 2.0, no Apache 2.0, con restricciones sobre su uso como
  servicio; el ecosistema Python está dividido en múltiples paquetes (`arize-phoenix`,
  `openinference`, `phoenix-evals`) que multiplican la superficie de dependencias; los scorers
  propios exigen más código de pegamento que el SDK unificado de MLflow.

4. **Opción D — Langfuse autohospedado**:
- *Ventajas*: núcleo de código abierto bajo licencia MIT; UI muy completa para trazas, prompts y
  evaluación; autohospedaje documentado con Docker Compose.
- *Desventajas*: el despliegue autohospedado completo requiere 6–7 contenedores incluyendo
  ClickHouse, Redis y MinIO, con alto consumo de RAM inadmisible para un entorno local de
  desarrollo; la evaluación de tipo dataset + scorers es menos directa que el SDK unificado; y la
  operación de esa pila auxiliar se convierte en carga permanente del taller.

## 3. Decisión Arquitectónica
Se elige la **Opción A**: adoptar MLflow 3 autohospedado como plataforma de evaluación de
IncidentOps, desplegado como un único contenedor sobre volumen SQLite bajo `profiles: ["eval"]`
junto a la base de datos aislada `db-eval` (pgvector, puerto 5433), separada de la `db` operativa
de la aplicación. Todo el código de evaluación reside en `evals/`, fuera del núcleo hexagonal:
datasets dorados, scorers deterministas (`@scorer`), jueces LLM (`make_judge` sobre el proveedor
`gemini:/`, parametrizado por `GEMINI_JUDGE_MODEL`) y runners comparativos. La frontera se hace
exigible por la verificación estática existente: `mlflow` queda vetado por Ruff (`TID251`) en
`src/domain/`, `src/application/` y `src/adapters/inbound/`, de modo que ninguna capa del núcleo
puede importar la plataforma; `evals/` sí la importa, igual que `tests/` consume pytest. Las
evaluaciones en vivo corren contra los contenedores dedicados del perfil `eval` y jamás contra la
base operativa; la suite de pruebas de la evaluación es 100% offline con dobles, sin red ni
credenciales.

El diagrama muestra solo la estructura de aislamiento: `evals/` y los contenedores del perfil
`eval` forman un perímetro separado del núcleo hexagonal y de la `db` operativa; las flechas
sólidas son dependencias de código; las discontinuas, uso en tiempo de ejecución contra
infraestructura dedicada.

```mermaid
flowchart LR
    subgraph EVALS["Perímetro de evaluación (evals/)"]
        DS["Datasets dorados"]
        SC["Scorers deterministas y juez LLM"]
        RN["Runners comparativos"]
    end

    subgraph PEEVAL["Perfil eval (docker-compose)"]
        DBE["db-eval (pgvector, :5433)"]
        MLF["mlflow (MLflow 3, :5000)"]
    end

    subgraph CORE["Núcleo hexagonal (src/)"]
        DOM["Dominio"]
        APP["Aplicación (puertos)"]
        OUT["Adaptadores de salida<br/>(agentes LangGraph)"]
    end

    PROD["db operativa (:5432)"]

    DS --> SC
    SC --> RN
    RN --> OUT
    RN -.-> DBE
    RN -.-> MLF
    OUT -.-> DBE
    CORE --> PROD
```

`evals/` depende del núcleo para invocar a los mismos clasificadores y detectores que produce la
aplicación (nunca al revés), y contra `db-eval`/`mlflow` solo hay uso en tiempo de ejecución: el
núcleo y la base operativa permanecen estructuralmente ajenos a la plataforma de evaluación.

## 4. Consecuencias y Trade-offs
- **Positivas**: la comparación baseline-vs-agente pasa de impresión a evidencia reproducible con
  corridas nombradas comparables en UI; el núcleo hexagonal queda intacto y protegido por la misma
  puerta estática que ya vigila sus otras dependencias; la base operativa nunca se contamina: el
  corpus de evaluación se siembra en `db-eval` dedicada; la licencia Apache 2.0 y el contenedor
  único mantienen el costo local en un mínimo; el mismo SDK cubre scorers deterministas y jueces
  LLM, evitando la multiplicidad de paquetes de las alternativas; y los artifacts/trazas de MLflow
  permiten auditar cada `rationale` caso por caso para la calibración humano-vs-juez.
- **Negativas / Trade-offs**: se asume el mantenimiento de dos contenedores adicionales del perfil
  `eval` y de una dependencia nueva (`mlflow`) en `pyproject.toml`; el juez LLM consume cuota del
  proveedor y su confiabilidad no es gratuita: exige auditoría periódica contra veredictos humanos
  (acuerdo simple y matriz de confusión), que pasa a ser parte de la definición de terminado de
  cada suite; el backend SQLite del servidor limita el volumen de corridas (aceptable para el
  corpus del taller, no para un registro permanente de producción); y una migración futura de
  plataforma obliga a reescribir scorers y runners, costo mitigado porque los datasets dorados y
  los veredictos esperados viven en JSON neutro, no en la plataforma.
