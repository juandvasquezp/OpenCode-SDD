# Bitácora de Evaluación de Agentes (*Graders & Evals*) — Semana 4 (`EVALS_LOG.md`)
**Estudiante(s)**: `Juan David Vásquez Pinzón`
**Fecha**: `2026-12-10`
**Modelos Utilizados (`GEMINI_MODEL` / `GEMINI_JUDGE_MODEL` / `GEMINI_EMBEDDING_MODEL`)**:
`gemini-3.5-flash-lite / gemini-3.1-flash-lite / gemini-embedding-001`
**Servidor MLflow (`MLFLOW_TRACKING_URI`)**: `http://localhost:5000`

> Nota de numeración: el taller denomina "ADR-006 / Feature 006 / Hito 006" a esta entrega, pero
> el registro del repositorio ya usaba esos números (ADR-006 = búsqueda semántica pgvector,
> specs/006 = duplicados semánticos, H006 = duplicados). Por append-only del registro ADR, la
> numeración real de esta entrega es **ADR-009**, **Feature `specs/008-triage-agent-evals`** e
> **Hito H008**.

---
## 1. Comparación Cuantitativa: *Baseline* Determinista vs. Agentes LangGraph (MLflow 3)

### 1.1 Deduplicación (`incidentops-dedup-evals` — 8 casos)

| Corrida en MLflow | `duplicate_decision_exact/mean` | `short_circuit_strategy/mean` | `dedup_rationale_groundedness/mean` | Observaciones Clave por Caso |
| :--- | :---: | :---: | :---: | :--- |
| `dedup_heuristic_baseline` | 0.375 | 0.000 | 0.000 | Acierta solo los duplicados léxicos con clave compartida (INC-1006, INC-1008, INC-3101); cae en las 4 trampas como falso positivo por clave determinista (INC-3203 OOM Redis, INC-4101 disco lleno, INC-4102 HMAC, INC-4103 cronjobs) y agrupa INC-3202 con INC-1003 en vez de INC-1001. Su `rationale` mecánico ("N incidentes comparten la clave...") recibe `no` del juez en los 8 casos. |
| `dedup_langgraph_agent` | 0.750 | 0.625 | 0.700 | Rechaza correctamente las trampas INC-3203 y detecta INC-1008/INC-3101/INC-1006; falla en INC-3202 (rechaza un duplicado real del gateway) y degrada a `heuristic_fallback` en INC-4101 (castigado por `short_circuit_strategy`); en INC-4102/INC-4103 gastó verificación LLM cuando se esperaba cortocircuito semántico. El juez premia 6/8 justificaciones fundamentadas en causa raíz. |

### 1.2 Triaje (`incidentops-triage-evals` — 10 casos)

| Corrida en MLflow | `severity_exact_match/mean` | `team_exact_match/mean` | `domain_contract_and_strategy/mean` | `triage_rationale_quality/mean` | Observaciones Clave por Caso |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `triage_rules_baseline` | 0.800 | 0.900 | 0.000 | 0.500 | Falla la severidad de la trampa léxica INC-1002 (P2→P3, la regla ignora la urgencia del negocio) y del borde nuevo INC-4301 (P1→P2 con equipo Backend-Core en vez de Platform-SRE: el motor literal no reconoce Ingress/Kubernetes). El contrato de estrategia es 0.000 **por diseño**: la corrida exige `langgraph_agent` y el baseline reporta `heuristic`. El juez solo aprueba 5/10 justificaciones mecánicas de las reglas. |
| `triage_langgraph_agent` | 0.900 | 1.000 | 1.000 | 0.700 | Clasifica al equipo correcto en los 10 casos y cumple el contrato pleno (sin degradaciones a `heuristic_fallback`). Única falla de severidad: INC-1002 (P2→P3, minimiza la urgencia "hoy mismo"). El caso nuevo de borde INC-4301 (P1/Platform-SRE) que el baseline falla, el agente lo acierta usando el historial semántico. El juez reprueba 3 justificaciones incompletas o incoherentes (ver §2). |

---
## 2. Auditoría de Calibración Humano-vs-Juez (`triage_rationale_quality` sobre `triage_langgraph_agent`)

| Caso | Severidad / Equipo Obtenidos | Veredicto Humano (`yes`/`no`) | Veredicto Juez LLM (`yes`/`no`) | ¿Acuerdo? | Comentario Crítico / Motivo de Desacuerdo |
| :--- | :--- | :---: | :---: | :---: | :--- |
| `TRIAGE-01` | P0 / Backend-Core | `yes` | `yes` | ✅ | Fundamentada en el 502 y el bloqueo total del flujo de ingresos; justifica P0 y el equipo. |
| `TRIAGE-02` | P3 / Security-IAM | `no` | `no` | ✅ | La justificación ignora la urgencia explícita del reporte ("hoy mismo", informe a la junta) y minimiza el impacto solo por ser un usuario; no justifica coherentemente la severidad frente al impacto descrito. |
| `TRIAGE-03` | P2 / Backend-Core | `yes` | `yes` | ✅ | Degradación parcial sin errores sobre grandes volúmenes: fundamentada y coherente con P2. |
| `TRIAGE-04` | P3 / Backend-Core | `no` | `no` | ✅ | Justifica la severidad (solicitud estética sin impacto operativo) pero **no justifica el equipo**: nada del `rationale` conecta con Backend-Core. El juez acierta en el veredicto aunque su argumento (incoherencia equipo-componente) es discutible: en el vocabulario cerrado de IncidentOps, Backend-Core es el equipo esperado para `frontend-ui`. |
| `TRIAGE-05` | P1 / Data-DBA | `yes` | `yes` | ✅ | El 94 % del pool con timeouts y el riesgo inminente de caída justifican P1 y Data-DBA. |
| `TRIAGE-06` | P0 / Security-IAM | `yes` | `yes` | ✅ | IDOR activo con fuga de facturas entre organizaciones: fundamentado y justifica la atención inmediata de seguridad. |
| `TRIAGE-07` | P3 / Platform-SRE | `yes` | `yes` | ✅ | Rotación programada en staging con 14 días de margen: coherente con P3 y el equipo de plataforma. |
| `TRIAGE-08` | P0 / Backend-Core | `yes` | `yes` | ✅ | "Pasarela de pagos" es una inferencia razonable del checkout caído con cobros fallidos en todos los comercios; fundamenta P0 y el equipo. |
| `TRIAGE-09` | P0 / Backend-Core | `yes` | `yes` | ✅ | Caída total del servicio de pagos en el checkout, coherente con el historial semántico citado. |
| `TRIAGE-10` | P1 / Platform-SRE | `no` | `no` | ✅ | La justificación explica bien la severidad, pero la clasificación completa es internamente incoherente: el reporte describe Ingress de Kubernetes y la salida asigna componente `database-cluster` con clave de agotamiento de pool — información que no está en el reporte ni se justifica. Una justificación que deja sin explicar esa contradicción no supera la rúbrica de coherencia. |

### Matriz de Confusión 2×2 y Análisis del Juez
- **TP** (Humano=`yes`, Juez=`yes`): `7` | **TN** (Humano=`no`, Juez=`no`): `3`
- **FP del juez** (Humano=`no`, Juez=`yes`): `0` | **FN del juez** (Humano=`yes`, Juez=`no`): `0`
- **Acuerdo simple (`(TP + TN) / 10`)**: `100%` *(Kappa de Cohen κ = 1.0: con 7 `yes` y 3 `no`, el
  acuerdo esperado al azar es pe = 0.7·0.7 + 0.3·0.3 = 0.58, y κ = (1.0 − 0.58)/(1 − 0.58) = 1.0,
  acuerdo perfecto; un juez inútil que respondiera siempre `yes` habría obtenido solo 70 % de
  acuerdo simple — exactamente el engaño que κ corrige)*
- **Propuesta de mejora concreta a la rúbrica del juez**: el juez evaluó la asignación de equipo
  contra conocimiento externo suyo (consideró incoherente Backend-Core para un componente
  `frontend-ui`, cuando en el vocabulario cerrado de IncidentOps es el equipo correcto y
  esperado). Para reducir ese riesgo de **falso negativo** (y futuros FN si el clasificador
  acierta con equipos contraintuitivos), las instrucciones de `make_judge` deberían incluir el
  vocabulario cerrado de equipos con su significado operativo (p. ej. "Backend-Core es el equipo
  de ingeniería de producto, incluye cambios de interfaz; Platform-SRE es el equipo de
  plataforma/Kubernetes; Security-IAM de identidad y acceso; Data-DBA de bases de datos") y
  restringir la regla de coherencia a "la justificación debe conectar el equipo con la causa raíz
  descrita", no con criterios propios del juez. También conviene exigir explícitamente que el
  `rationale` mencione la causa raíz **y** el equipo, para castigar justificaciones incompletas
  (TRIAGE-04) sin depender de inferencias.

---
## 3. Análisis Arquitectónico y Metodológico

1. **Elección de Plataforma (`ADR-009`)**: MLflow 3 autohospedado resultó más adecuado porque un
   único contenedor liviano (volumen SQLite, licencia Apache 2.0) se pliega al patrón de
   orquestación ya existente (`profiles: ["eval"]` junto a `db-eval`), sin cuentas externas ni
   licencias pagas: LangSmith solo es gratuito en la nube (SaaS con cuenta externa y datos de
   incidentes saliendo del entorno) y su autohospedaje está restringido al plan Enterprise pago en
   Kubernetes; Arize Phoenix usa licencia Elastic License 2.0 y fragmenta su ecosistema en
   múltiples paquetes Python; Langfuse MIT es autohospedable pero exige 6–7 contenedores
   (ClickHouse, Redis, MinIO) con un consumo de RAM inadmisible para un entorno local de
   desarrollo. El SDK unificado de MLflow 3 (`mlflow.genai.evaluate()` con `@scorer` y
   `make_judge` sobre el proveedor `gemini:/` ya usado por los agentes) cubre scorers
   deterministas y jueces LLM con una sola dependencia. Ruff (`TID251`) protege el núcleo
   hexagonal vetando `mlflow` en `src/domain/`, `src/application/` y `src/adapters/inbound/`:
   la plataforma solo puede vivir en `evals/`, y la verificación estática lo hace exigible en
   cada cambio, no una convención voluntaria.

2. **Sesgos del *LLM-as-a-Judge***: separar `GEMINI_JUDGE_MODEL` (`gemini-3.1-flash-lite`) de
   `GEMINI_MODEL` (`gemini-3.5-flash-lite`) mitiga el sesgo de auto-preferencia: el juez no es el
   mismo modelo que produjo la justificación que audita, por lo que no tiende a aprobar su propio
   estilo de redacción. `generate_rationale_first=True` obliga al juez a razonar la auditoría
   antes de emitir el veredicto, mitigando el sesgo de verbosidad (no premia justificaciones
   largas por su longitud sino por su contenido: el `rationale` mecánico del baseline, aunque
   uniforme, recibió `no` sistemáticamente). El acuerdo simple puede engañar con clases
   desbalanceadas: con 7/10 `yes`, un juez que siempre respondiera `yes` lograría 70 % de acuerdo
   sin evaluar nada; por eso se complementa con κ de Cohen (acuerdo corregido por azar), que aquí
   fue 1.0 y sí distingue al juez útil del trivial.

3. **Orden Causal (`ADR-009` $\rightarrow$ Constitución $\rightarrow$ Spec Kit `008`)**:
   `/speckit.clarify` fijó las ambigüedades que habrían generado retrabajo: el contrato exacto de
   `inputs`/`expectations` del golden dataset y de la función de predicción (MLflow invoca
   `predict_fn(**inputs)`), la estrategia del baseline sin tocar `src/` (el constructor real no
   acepta `strategy_name`; el baseline corre en modo por defecto `heuristic` y el scorer de
   contrato lo puntúa `no` por diseño, distinguiéndolo de la degradación `heuristic_fallback`),
   que el juez evalúa ambas corridas, la protección de cuota (rate limit + `--skip-judge`) y el
   caso nuevo de borde TRIAGE-10. `/speckit.analyze` detectó 0 inconsistencias críticas entre
   spec/plan/tasks y previno dos fallos conocidos: la métrica del juez solo se agrega fijando
   `aggregations=["mean"]` (`make_judge` deja la lista vacía) y las trazas competidoras del
   auto-tracing de Gemini exigen deshabilitar el autolog — ambas lecciones heredadas de la suite
   de duplicados e incorporadas a `research.md` antes de escribir código.

---
## 4. Evidencia de Verificación

### 4.1 Análisis Estático (`uv run ruff check src/ evals/ tests/`) y Suite *Offline* (`uv run pytest -v`)

```text
$ uv run ruff check src/ evals/ tests/
All checks passed!

$ uv run pytest -v
tests/test_week4_triage_evals.py::test_golden_dataset_diez_casos_con_cobertura_completa PASSED
tests/test_week4_triage_evals.py::test_load_triage_dataset_devuelve_inputs_y_expectations PASSED
tests/test_week4_triage_evals.py::test_severity_exact_match_casos_positivo_y_negativo PASSED
tests/test_week4_triage_evals.py::test_team_exact_match_casos_positivo_y_negativo PASSED
tests/test_week4_triage_evals.py::test_domain_contract_and_strategy_contrato_pleno_puntua_yes PASSED
tests/test_week4_triage_evals.py::test_domain_contract_and_strategy_rechaza_literales_fuera_de_vocabulario PASSED
tests/test_week4_triage_evals.py::test_domain_contract_and_strategy_detecta_baseline_y_degradacion PASSED
tests/test_week4_triage_evals.py::test_build_triage_rationale_judge_construye_juez_sin_llamadas_de_red PASSED
tests/test_week4_triage_evals.py::test_build_triage_rationale_judge_respeta_gemini_judge_model PASSED
tests/test_week4_triage_evals.py::test_build_triage_rationale_judge_fija_agregacion_mean PASSED
tests/test_week4_triage_evals.py::test_build_predict_fn_devuelve_el_contrato_completo PASSED
tests/test_week4_triage_evals.py::test_build_predict_fn_clasifica_con_identificador_y_texto PASSED
[... todas las pruebas heredadas de las Semanas 2–3, test_week4_dedup_evals.py y
     test_week4_triage_evals.py ...]
======================= 173 passed, 18 warnings in 6.65s =======================
```

### 4.2 Salidas de Consola de las Corridas en MLflow (`run_dedup_eval` y `run_triage_eval`)

```text
$ uv run --env-file .env python -m evals.run_triage_eval

✨ Evaluation completed.  Run name: triage_rules_baseline      (Run ID: 39d7cdfbbfa24253bb7839fa6593b74e)
✨ Evaluation completed.  Run name: triage_langgraph_agent    (Run ID: 2ab820c552cf4ba7acc64cf7d2a6d485)

=== Resumen comparativo (incidentops-triage-evals) ===
Métrica                                 triage_rules_baseline       triage_langgraph_agent
----------------------------------------------------------------------------------------
domain_contract_and_strategy/mean       0.000                       1.000
severity_exact_match/mean              0.800                       0.900
team_exact_match/mean                  0.900                       1.000
triage_rationale_quality/mean          0.500                       0.700
```

Verificado en `http://localhost:5000`: el experimento `incidentops-triage-evals` muestra las dos
corridas nombradas comparables lado a lado en sus 4 métricas; el detalle por caso (trazas con
entradas, salidas y assessments de cada scorer y del juez) se exportó con el inspector CLI a
`evals/triage_report.md` (`uv run --env-file .env python -m evals.inspect_eval --experiment
incidentops-triage-evals --output evals/triage_report.md`). Las corridas de deduplicación de la
Práctica Guiada (`incidentops-dedup-evals`, informe en `evals/dedup_report.md`) siguen visibles y
comparables en el mismo servidor.
