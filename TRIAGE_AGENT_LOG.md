# Bitácora de Agentes, RAG Semántico y MCP — Semana 3 (`TRIAGE_AGENT_LOG.md`)

**Estudiante(s)**: `Juan David Vásquez Pinzón`

**Fecha**: `2026-12-01`

**Modelo Gemini Utilizado (`GEMINI_MODEL` / `GEMINI_EMBEDDING_MODEL`)**: `gemini-3.5-flash-lite / gemini-embedding-001`

> Nota de numeración: en este repositorio la feature se especificó como
> `specs/007-langgraph-triage-agent` (los números 001–006 estaban tomados; el "005" del enunciado
> corresponde a `specs/005-adaptador-mcp`) y su decisión de respaldo es **ADR-008** (ADR-005 es el
> adaptador MCP). Esta bitácora usa los identificadores reales del repo.

---

## 1. Comparación Empírica: Reglas Deterministas vs. Agente LangGraph de Triaje (Casos 1–6 vía MCP)

Ejecutado contra PostgreSQL + pgvector con semilla histórica (`INC-3201/3202/3203`, P0 abiertos) y
los incidentes creados en la primera sesión (`INC-9C438AA8`, `INC-922F6179`). La columna de reglas
se obtuvo con `env -u GEMINI_API_KEY` (clasificador de reglas compuesto por defecto); la del agente,
con el servidor MCP `incidentops` conectado a PostgreSQL + `GEMINI_API_KEY`.

| Caso | Descripción Resumida | Clasificación Esperada | Salida `triage_rules.py` (Heurística) | Salida `LangGraphTriageAgent` (vía MCP) | `strategy` & `similar_incident_ids` |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | 502 gateway de pagos | P0 · payments-gateway · Backend-Core | P0 · payments-gateway · Backend-Core · `payments-gateway:http-502-outage` (coincide) | P0 · payments-gateway · Backend-Core · misma clave; persistido e indexado | `triage_strategy="langgraph_agent"`; `similar_incident_ids: [INC-9C438AA8, INC-3201, INC-922F6179]`; `duplicate_of` con 4 abiertos |
| **2** | Checkout caído sin `"502"` | P0 · payments-gateway · Backend-Core (prueba de fuego) | P0 · payments-gateway · Backend-Core — las reglas **actuales** ya cubren "facturación caída"; el heurístico **legacy** de Semana 1 no lo cubría | P0 · payments-gateway · Backend-Core; el detector semántico lo enlazó con el Caso 1 | `triage_strategy="langgraph_agent"`; `similar_incident_ids: [INC-922F6179, INC-3202, CASO-1-MCP]`; `duplicate_of` con 5 abiertos |
| **3** | Cuenta personal bloqueada `"hoy"` | P2 (expectativa inicial); canónica de INC-1002: **P3 · auth-identity · Security-IAM** | P3 · **infra-certificates · Platform-SRE** · `tls-certificate-expiry` — **falso positivo de componente**: la palabra "certificado" desvía a rotación de TLS | `langgraph_agent`: P3 · auth-identity · Security-IAM · `account-lockout` (correcta, coincide con la canónica). En una corrida MCP el LLM falló transitoriamente y degradó a las reglas | `langgraph_agent` con referencias del historial; la corrida degradada: `heuristic_fallback`, P3 · infra-certificates, **conservando las referencias consultadas** |
| **4** | Fuga entre empresas (`tenant_id`) | P0/P1 · Security-IAM o Backend-Core | P0 · reporting-api · Security-IAM · `idor-cross-tenant-exposure` (la regla actual ya lo cubre; el legacy daba P3) | P0 · reporting-api · Security-IAM · misma clave, con justificación IDOR propia | `strategy="langgraph_agent"`; `similar_incident_ids: []` (sin antecedentes IDOR en el índice) |
| **5** | Cobro en carrito (similitud histórica) | P0 · payments-gateway · Backend-Core + referencias de los Casos 1/2 | P0 · payments-gateway · Backend-Core | P0 · payments-gateway · Backend-Core, justificando "consistencia con los incidentes históricos similares" | `strategy="langgraph_agent"`; `similar_incident_ids: [INC-922F6179, INC-3202, CASO-2-MCP]` — incluye el Caso 2 recién creado; en la primera sesión `[INC-922F6179, INC-3202, INC-3201]` con `INC-9C438AA8` fuera del corte top-3 |
| **6** | Ejecución sin `GEMINI_API_KEY` (*Fallback*) | La aplicación nunca falla; clasificación válida | `heuristic` (baseline compuesto sin clave) | — | Sin clave: `strategy="heuristic"`, exit 0 (MCP contra PostgreSQL conectado). Con clave inválida: `heuristic_fallback`, exit 0. En vivo: un fallo SSL real del proveedor degradó a `heuristic_fallback` conservando referencias (CLI), y un fallo transitorio del LLM degradó por MCP |

**Análisis crítico propio:**

- **El Caso 3 es un éxito completo del agente, no un parcial.** La expectativa "P2" contradice el
  fixture canónico: `CONTEXT_LOG.md` §1.2 fija INC-1002 (el mismo reporte) como
  **P3/auth-identity/Security-IAM**. El agente con `langgraph_agent` dio exactamente la clasificación
  canónica y, además, corrigió el verdadero fallo de las reglas actuales en este texto: el falso
  positivo de **componente** ("certificado" → infra-certificates/Platform-SRE en vez de
  auth-identity/Security-IAM). El falso positivo P0 por "hoy" era del heurístico legacy de Semana 1;
  el que sobrevive en las reglas actuales es el de componente, y el agente lo eliminó.
- **El Caso 3 degradado (`heuristic_fallback`) evidencia el trade-off del respaldo**: garantiza
  disponibilidad (nunca falló, exit 0, JSON limpio) pero hereda la precisión de las reglas — en este
  texto, el componente equivocado. El respaldo es una garantía de disponibilidad, no de calidad.
- **La "prueba de fuego" del Caso 2 es histórica**: las reglas actuales (post-refactor de Semana 1)
  ya clasifican esa parafrasis; quien no lo hacía era el heurístico legacy. El valor diferencial del
  agente ahí fue el **enlace semántico de duplicados** (`duplicate_of` con 5 abiertos) y la
  justificación razonada, no la severidad.
- **El corte top-3 del Caso 5 es de diseño** (FR-004: máximo 3 referencias, `limit=3`,
  `min_similarity=0.45`): `INC-9C438AA8` quedó fuera por orden de similitud coseno. Es un trade-off
  asumido del contrato; subir el límite sería un cambio de spec, no un bug.
- **El Caso 6 distingue dos literales con semántica operativa distinta**: `heuristic` = la factory
  compuso el clasificador de reglas porque falta la clave (baseline); `heuristic_fallback` = el
  agente se compuso con clave pero degradó en runtime (clave inválida, timeout, red o salida fuera
  de vocabulario). Ambos caminos se observaron en vivo con exit 0.

---

## 2. Arquitectura Agéntica, Recuperación Semántica y MCP

1. **MCP como Adaptador Primario Hexagonal**: `src/adapters/inbound/mcp_server.py` se integra sobre
   `IncidentService` sin duplicar lógica: `create_mcp_server(service=None)` compone el servicio vía
   `create_incident_service()` (factory, el único punto de composición) y cada herramienta
   `@mcp.tool()` solo traduce argumentos, serializa la salida y mapea excepciones del servicio a
   `ToolError` con prefijos estables (`invalid_argument`, `not_found`, `conflict`,
   `configuration`, `storage_unavailable`, `internal_error`). Ninguna regla de negocio vive en el
   adaptador: la validación es exclusiva del caso de uso y los vocabularios del dominio
   (`src/domain/` queda intacto, sin importar `mcp` — vetado por `ruff.toml` TID251 y verificado
   por `tests/test_architecture.py` con `ast`). El transporte `stdio` reserva `stdout` para el
   protocolo JSON-RPC del SDK: cualquier `print` de diagnóstico corrompería la trama que el cliente
   está parseando, por eso todo diagnóstico va a `sys.stderr` (lo verifica
   `test_bdd_mcp_no_escribe_en_stdout`). La paridad REST/CLI/MCP se conserva porque los tres
   invocan el mismo `IncidentService`; con H007, los tres exponen `strategy`/`triage_strategy` y
   `similar_incident_ids` (probado campo a campo en
   `test_bdd_paridad_multi_adaptador_rest_cli_mcp`).

2. **RAG sobre Historial de Incidentes vs. Búsqueda Pura**: el nodo `retrieve_similar_incidents` del
   `LangGraphTriageAgent` consulta `IncidentSemanticSearchPort` (pgvector, ADR-006) **antes** de
   razonar y convierte el historial en evidencia: los incidentes parecidos —abiertos y resueltos—
   se inyectan en el prompt como referencia de contexto para inspirar `component`,
   `recommended_team` y `duplicate_group_key` de forma consistente con la historia, y sus IDs
   viajan a la salida (`similar_incident_ids`) para que el operador sepa qué se consultó. Es RAG de
   **contexto**, no de **respuesta**: no hay playbooks precocinados que devolver. Comparado con el
   patrón *Retrieve + Verify* del Agente de Duplicados (ADR-007), las diferencias son de propósito y
   de contrato: (a) el triaje recupera con `only_open=False` (los incidentes resueltos son
   precisamente el antecedente valioso), `limit=3` y `min_similarity=0.45`, mientras el detector de
   duplicados usa `only_open=True` (solo un abierto puede ser duplicado), `limit=5` y
   `min_similarity=0.50`; (b) el triaje **no verifica** la recuperación — las referencias son
   evidencia consultada, no veredicto — mientras que el detector añade el nodo `verify_duplicates`
   donde el LLM debe confirmar identificadores ya recuperados (filtra invenciones) y cortocircuita
   sin candidatos; (c) ante fallo del almacén el triaje **continúa sin contexto** (FR-005: nunca
   aborta), mientras que el detector **degrada al heurístico** porque sí debe producir una decisión
   de duplicado. La búsqueda pura (`search_similar_incidents` como herramienta MCP) queda como
   consulta explícita del operador; el RAG del agente la ejecuta automáticamente como primer paso
   del grafo.

3. **Resiliencia y *Fallback* Determinista**: conservar `RuleBasedTriageClassifier` detrás de
   `TriageClassifierPort` mitiga los riesgos operativos reales de las APIs gratuitas de Gemini,
   varios observados en vivo en esta bitácora: (a) **cuota y rate-limit** — el Caso 3 vía MCP
   degradó por un fallo transitorio del LLM tras varias llamadas seguidas; (b) **fallos de red** —
   un `SSL: UNEXPECTED_EOF_WHILE_READING` real degradó una clasificación CLI a `heuristic_fallback`
   conservando las referencias; (c) **claves inválidas o expiradas** — el experimento con clave
   inválida terminó en `heuristic_fallback` con exit 0; (d) **deriva del modelo** — una salida
   fuera de los vocabularios cerrados (severidad, equipo, clave) se captura como degradación porque
   `TriageResult.__post_init__` del dominio falla ruidosamente y el grafo transita al nodo de
   reglas; (e) **deprecación del proveedor** — cambiar de modelo solo toca el adaptador outbound.
   El resultado operativo: el triaje —la puerta de entrada de todo incidente y paso previo al SLA—
   **nunca depende de la disponibilidad externa**, el costo queda acotado (una llamada del modelo
   por clasificación, solo tras resolver el contexto) y la reproducibilidad se conserva en el
   camino por defecto (RNF-004), que es además el que corre en desarrollo y pruebas sin red.

4. **Orden Causal (ADR-008 → Constitución → Spec Kit)**: la gobernanza precedió a la
   especificación. Primero **ADR-008** (Aceptado, 2026-12-01) documentó la decisión estructural —
   `TriageClassifierPort` con agente LangGraph en outbound y las reglas del dominio como
   *baseline* y respaldo — y marcó en *Reemplaza a* la excepción parcial a ADR-003 y a la
   constitución §1.2. Luego la **constitución** se enmendó (v1.2.0: el clasificador con IA vive en
   `src/adapters/outbound/` implementando el puerto, con respaldo determinista garantizado y
   pruebas 100% offline; el dominio permanece puro), lo que volvió vinculante el camino. Recién
   entonces corrió la tubería Spec Kit sobre `specs/007-langgraph-triage-agent`.
   `/speckit.clarify` resolvió las ambigüedades de contrato: nombres de campos (`strategy` en triaje
   vs `triage_strategy` en creación, para no colisionar con la estrategia de duplicados),
   compatibilidad hacia atrás (campos aditivos con defaults), parámetros de recuperación
   (`only_open=False`, `limit=3`, `min_similarity=0.45`), la regla estricta de fallback, la
   validación de entradas antes del clasificador y la composición por `GEMINI_API_KEY`; más dos
   preguntas abiertas: conservar `similar_incident_ids` en el fallback (evidencia consultada) y
   habilitar el agente sin almacén vectorial. `/speckit.analyze` validó antes de implementar:
   cobertura 100% de los 10 FR, las 5 citas de campos restringidos contra `data-model.md`,
   alineación con la constitución v1.2.0 y **cero hallazgos críticos o altos** (solo 1 medio y 2
   bajos, documentados).

---

## 3. Evidencia de Verificación

### 3.1 Análisis Estático (`uv run ruff check src/`) y Suite de Pruebas (`uv run pytest -v`)

> Condición de entorno (RNF-001): la suite está diseñada para correr **sin** `DATABASE_URL` ni
> `GEMINI_API_KEY` en el entorno (repositorio `:memory:` y dobles de prueba). Si el daemon hereda el
> `.env`, los fixtures de `conftest.py` seleccionan el PostgreSQL compartido y el aislamiento se
> rompe; por eso la evidencia se capturó con
> `env -u DATABASE_URL -u GEMINI_API_KEY -u GEMINI_MODEL -u GEMINI_EMBEDDING_MODEL`.

```text
$ uv run ruff check src/
All checks passed!

$ uv run pytest -v
tests/test_architecture.py::test_domain_no_importa_frameworks_ni_adaptadores PASSED [  0%]
tests/test_architecture.py::test_application_solo_depende_del_dominio_y_de_la_stdlib PASSED [  1%]
tests/test_architecture.py::test_outbound_solo_stdlib_dominio_y_aplicacion PASSED [  2%]
tests/test_architecture.py::test_inbound_no_importa_repositorios_concretos PASSED [  2%]
tests/test_bdd_mcp_server.py::test_bdd_mcp_triage_clasifica_igual_que_el_servicio PASSED [  3%]
tests/test_bdd_mcp_server.py::test_bdd_mcp_triage_rechaza_texto_vacio PASSED [  4%]
tests/test_bdd_mcp_server.py::test_bdd_mcp_create_persiste_y_es_visible PASSED [  4%]
tests/test_bdd_mcp_server.py::test_bdd_mcp_create_autogenera_identificador PASSED [  5%]
tests/test_bdd_mcp_server.py::test_bdd_mcp_create_conflicto_por_identificador PASSED [  6%]
tests/test_bdd_mcp_server.py::test_bdd_mcp_summary_almacen_vacio PASSED  [  7%]
tests/test_bdd_mcp_server.py::test_bdd_mcp_summary_paridad_con_el_servicio PASSED [  7%]
tests/test_bdd_mcp_server.py::test_bdd_mcp_summary_componente_vacio PASSED [  8%]
tests/test_bdd_mcp_server.py::test_bdd_mcp_sla_inexistente PASSED        [  9%]
tests/test_bdd_mcp_server.py::test_bdd_mcp_sla_referencia_anterior_a_la_creacion PASSED [  9%]
tests/test_bdd_mcp_server.py::test_bdd_mcp_sla_paridad_con_el_servicio PASSED [ 10%]
tests/test_bdd_mcp_server.py::test_bdd_mcp_lifecycle_consulta_ciclo_de_vida PASSED [ 11%]
tests/test_bdd_mcp_server.py::test_bdd_mcp_search_similar_paridad_con_el_servicio PASSED [ 11%]
tests/test_bdd_mcp_server.py::test_bdd_mcp_search_similar_query_vacia PASSED [ 12%]
tests/test_bdd_mcp_server.py::test_bdd_mcp_search_similar_sin_almacen PASSED [ 13%]
tests/test_bdd_mcp_server.py::test_bdd_mcp_health_ok PASSED              [ 14%]
tests/test_bdd_mcp_server.py::test_bdd_mcp_health_no_disponible PASSED   [ 14%]
tests/test_bdd_mcp_server.py::test_bdd_mcp_expone_las_siete_herramientas PASSED [ 15%]
tests/test_bdd_mcp_server.py::test_bdd_mcp_docstrings_detallados PASSED  [ 16%]
tests/test_bdd_mcp_server.py::test_bdd_mcp_anotaciones_solo_lectura PASSED [ 16%]
tests/test_bdd_mcp_server.py::test_bdd_mcp_no_escribe_en_stdout PASSED   [ 17%]
tests/test_bdd_mcp_server.py::test_bdd_mcp_factory_compone_el_servicio PASSED [ 18%]
tests/test_bdd_semantic_duplicates.py::test_bdd_creacion_con_detector_inyectado_usa_su_veredicto PASSED [ 19%]
tests/test_bdd_semantic_duplicates.py::test_bdd_creacion_sin_detector_conserva_el_comportamiento_anterior PASSED [ 19%]
tests/test_bdd_semantic_duplicates.py::test_bdd_creacion_indexa_el_incidente_tras_persistirlo PASSED [ 20%]
tests/test_bdd_semantic_duplicates.py::test_bdd_fallo_de_indexacion_no_aborta_el_registro PASSED [ 21%]
tests/test_bdd_semantic_duplicates.py::test_bdd_creacion_con_grafo_degrada_si_falla_el_almacen PASSED [ 21%]
tests/test_bdd_semantic_duplicates.py::test_bdd_busqueda_semantica_devuelve_los_campos_del_contrato PASSED [ 22%]
tests/test_bdd_semantic_duplicates.py::test_bdd_busqueda_semantica_rechaza_query_vacia PASSED [ 23%]
tests/test_bdd_semantic_duplicates.py::test_bdd_busqueda_semantica_rechaza_limite_fuera_de_rango[0] PASSED [ 23%]
tests/test_bdd_semantic_duplicates.py::test_bdd_busqueda_semantica_rechaza_limite_fuera_de_rango[-1] PASSED [ 24%]
tests/test_bdd_semantic_duplicates.py::test_bdd_busqueda_semantica_rechaza_limite_fuera_de_rango[26] PASSED [ 25%]
tests/test_bdd_semantic_duplicates.py::test_bdd_busqueda_semantica_sin_almacen_no_se_degrada PASSED [ 26%]
tests/test_bdd_semantic_duplicates.py::test_bdd_factory_sqlite_compone_detector_heuristico PASSED [ 26%]
tests/test_bdd_semantic_duplicates.py::test_bdd_factory_postgres_con_clave_compone_el_grafo PASSED [ 27%]
tests/test_bdd_semantic_duplicates.py::test_bdd_factory_postgres_sin_clave_compone_detector_heuristico PASSED [ 28%]
tests/test_bdd_semantic_duplicates.py::test_bdd_detector_heuristico_sobre_repositorio_real PASSED [ 28%]
tests/test_domain_regression.py::test_casos_canonicos_conservan_su_clasificacion[INC-1001-expected0] PASSED [ 29%]
tests/test_domain_regression.py::test_casos_canonicos_conservan_su_clasificacion[INC-1002-expected1] PASSED [ 30%]
tests/test_domain_regression.py::test_casos_canonicos_conservan_su_clasificacion[INC-1003-expected2] PASSED [ 30%]
tests/test_domain_regression.py::test_casos_canonicos_conservan_su_clasificacion[INC-1004-expected3] PASSED [ 31%]
tests/test_domain_regression.py::test_casos_canonicos_conservan_su_clasificacion[INC-1005-expected4] PASSED [ 32%]
tests/test_domain_regression.py::test_casos_canonicos_conservan_su_clasificacion[INC-1006-expected5] PASSED [ 33%]
tests/test_domain_regression.py::test_casos_canonicos_conservan_su_clasificacion[INC-1007-expected6] PASSED [ 33%]
tests/test_domain_regression.py::test_casos_canonicos_conservan_su_clasificacion[INC-1008-expected7] PASSED [ 34%]
tests/test_domain_regression.py::test_casos_canonicos_conservan_su_clasificacion[INC-1009-expected8] PASSED [ 35%]
tests/test_domain_regression.py::test_casos_canonicos_conservan_su_clasificacion[INC-1010-expected9] PASSED [ 35%]
tests/test_langgraph_duplicate_detector.py::test_heuristico_encuentra_duplicados_abiertos_y_excluye_el_propio PASSED [ 36%]
tests/test_langgraph_duplicate_detector.py::test_heuristico_sin_coincidencias_no_marca_duplicado PASSED [ 37%]
tests/test_langgraph_duplicate_detector.py::test_sin_candidatos_cortocircuita_sin_llamar_al_modelo PASSED [ 38%]
tests/test_langgraph_duplicate_detector.py::test_verificacion_del_modelo_conserva_solo_candidatos_reales PASSED [ 38%]
tests/test_langgraph_duplicate_detector.py::test_verificacion_que_rechaza_todos_no_marca_duplicado PASSED [ 39%]
tests/test_langgraph_duplicate_detector.py::test_error_del_almacen_semantico_degrada_al_heuristico PASSED [ 40%]
tests/test_langgraph_duplicate_detector.py::test_error_del_modelo_degrada_al_heuristico PASSED [ 40%]
tests/test_langgraph_duplicate_detector.py::test_sin_gemini_api_key_degrada_al_heuristico PASSED [ 41%]
tests/test_mcp_server.py::test_servidor_reutiliza_el_servicio_inyectado PASSED [ 42%]
tests/test_mcp_server.py::test_serializacion_json_paridad_con_cli PASSED [ 42%]
tests/test_mcp_server.py::test_traduccion_de_errores_a_tool_error[error0-invalid_argument: raw_text] PASSED [ 43%]
tests/test_mcp_server.py::test_traduccion_de_errores_a_tool_error[error1-not_found: incident_id] PASSED [ 44%]
tests/test_mcp_server.py::test_traduccion_de_errores_a_tool_error[error2-conflict: incident_id] PASSED [ 45%]
tests/test_mcp_server.py::test_traduccion_de_errores_a_tool_error[error3-configuration: sin repositorio] PASSED [ 45%]
tests/test_mcp_server.py::test_errores_no_escriben_en_stdout_y_dejan_rastro_en_stderr PASSED [ 46%]
tests/test_pgvector_semantic_store.py::test_adaptador_cumple_el_puerto_sin_servidor PASSED [ 47%]
tests/test_pgvector_semantic_store.py::test_inicializacion_del_esquema_confirma_la_extension_antes_de_registrarla PASSED [ 47%]
tests/test_pgvector_semantic_store.py::test_index_incident_hace_upsert_con_vector_de_768 PASSED [ 48%]
tests/test_pgvector_semantic_store.py::test_search_similar_filtra_activos_excluye_y_ordena_por_similitud PASSED [ 49%]
tests/test_pgvector_semantic_store.py::test_search_similar_sin_filtro_de_activos_no_impone_estados PASSED [ 50%]
tests/test_pgvector_semantic_store.py::test_adaptador_valida_la_dimension_del_embedding PASSED [ 50%]
tests/test_pgvector_semantic_store.py::test_sin_gemini_api_key_falla_sin_construir_el_proveedor PASSED [ 51%]
tests/test_pgvector_semantic_store.py::test_modelos_de_dominio_son_inmutables PASSED [ 52%]
tests/test_pgvector_semantic_store.py::test_puertos_son_runtime_checkable PASSED [ 52%]
tests/test_spec_001_triage.py::test_escenario_1_caida_critica_de_pagos_por_http PASSED [ 53%]
tests/test_spec_001_triage.py::test_escenario_2_cuenta_individual_bloqueada PASSED [ 54%]
tests/test_spec_001_triage.py::test_escenario_3_entradas_vacias_por_http[payload0-raw_text] PASSED [ 54%]
tests/test_spec_001_triage.py::test_escenario_3_entradas_vacias_por_http[payload1-incident_id] PASSED [ 55%]
tests/test_spec_001_triage.py::test_http_json_malformado_responde_400_problem_json PASSED [ 56%]
tests/test_spec_001_triage.py::test_http_campo_faltante_responde_422_problem_json PASSED [ 57%]
tests/test_spec_001_triage.py::test_escenario_4_paridad_de_la_cli PASSED [ 57%]
tests/test_spec_001_triage.py::test_escenario_5_entradas_vacias_por_cli[args0-raw_text] PASSED [ 58%]
tests/test_spec_001_triage.py::test_escenario_5_entradas_vacias_por_cli[args1-incident_id] PASSED [ 59%]
tests/test_spec_001_triage.py::test_escenario_6_contrato_completo_y_operacion_stateless PASSED [ 59%]
tests/test_spec_002_summary.py::test_sqlite_repository_cumple_incident_repository_port PASSED [ 60%]
tests/test_spec_002_summary.py::test_bdd_resumen_global_excluyendo_resueltos PASSED [ 61%]
tests/test_spec_002_summary.py::test_bdd_caso_vacio_responde_con_ceros PASSED [ 61%]
tests/test_spec_002_summary.py::test_bdd_escalamiento_preventivo_al_75_por_ciento PASSED [ 62%]
tests/test_spec_002_summary.py::test_bdd_incumplimiento_estricto PASSED  [ 63%]
tests/test_spec_002_summary.py::test_bdd_minutos_por_cobertura_y_orden PASSED [ 64%]
tests/test_spec_002_summary.py::test_bdd_resumen_filtrado_por_componente PASSED [ 64%]
tests/test_spec_002_summary.py::test_bdd_filtro_insensible_y_validacion PASSED [ 65%]
tests/test_spec_002_summary.py::test_bdd_consulta_equivalente_por_cli PASSED [ 66%]
tests/test_spec_002_summary.py::test_cli_errores_y_formato PASSED        [ 66%]
tests/test_spec_002_summary.py::test_rendimiento_resumen_10_mil_incidentes PASSED [ 67%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_creacion_inicial_sin_duplicados_previos PASSED [ 68%]
tests/test_spec_003_lifecycle_sla.py::test_creacion_rechaza_titulo_y_texto_vacios PASSED [ 69%]
tests/test_spec_003_lifecycle_sla.py::test_creacion_sin_identificador_lo_autogenera PASSED [ 69%]
tests/test_spec_003_lifecycle_sla.py::test_creacion_con_identificador_existente_rechaza_conflicto PASSED [ 70%]
tests/test_spec_003_lifecycle_sla.py::test_creacion_con_estado_invalido_rechaza_422 PASSED [ 71%]
tests/test_spec_003_lifecycle_sla.py::test_creacion_sin_regla_de_triaje_es_error_explicito PASSED [ 71%]
tests/test_spec_003_lifecycle_sla.py::test_creacion_durable_entre_sesiones PASSED [ 72%]
tests/test_spec_003_lifecycle_sla.py::test_creacion_directa_como_resuelto PASSED [ 73%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_deteccion_de_duplicado_abierto PASSED [ 73%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_duplicado_resuelto_no_genera_aviso PASSED [ 74%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_duplicado_ordenado_del_mas_antiguo PASSED [ 75%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_auditoria_determinista_horario_habil PASSED [ 76%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_auditoria_posterior_al_vencimiento PASSED [ 76%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_auditoria_id_inexistente PASSED [ 77%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_auditoria_referencia_anterior_a_creacion PASSED [ 78%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_operacion_equivalente_cli PASSED [ 78%]
tests/test_spec_003_lifecycle_sla.py::test_cli_errores_y_formato PASSED  [ 79%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_consulta_ciclo_de_vida PASSED [ 80%]
tests/test_spec_004_runtime_health.py::test_bdd_chequeo_salud_ok_sqlite_memory PASSED [ 80%]
tests/test_spec_004_runtime_health.py::test_bdd_cli_health_ok PASSED     [ 81%]
tests/test_spec_004_runtime_health.py::test_bdd_health_no_disponible_503 PASSED [ 82%]
tests/test_spec_004_runtime_health.py::test_bdd_cli_health_fallo_exit_1 PASSED [ 83%]
tests/test_spec_004_runtime_health.py::test_bdd_chequeo_en_vivo_sin_cache PASSED [ 83%]
tests/test_spec_004_runtime_health.py::test_bdd_seleccion_de_motor_por_database_url PASSED [ 84%]
tests/test_spec_004_runtime_health.py::test_repositories_cumplen_puerto_sin_servidor PASSED [ 85%]
tests/test_spec_004_runtime_health.py::test_bdd_paridad_chequeo_web_terminal PASSED [ 85%]
tests/test_spec_004_runtime_health.py::test_bdd_imagen_reproducible_python_slim_con_uv PASSED [ 86%]
tests/test_spec_004_runtime_health.py::test_bdd_dockerignore_excluye_artefactos_locales PASSED [ 87%]
tests/test_spec_004_runtime_health.py::test_bdd_orquestacion_dos_servicios_con_healthchecks PASSED [ 88%]
tests/test_spec_007_triage_agent.py::test_bdd_triaje_agentico_de_reporte_parafraseado PASSED [ 88%]
tests/test_spec_007_triage_agent.py::test_bdd_rechazo_de_entradas_vacias_antes_del_agente PASSED [ 89%]
tests/test_spec_007_triage_agent.py::test_bdd_enriquecimiento_con_incidentes_historicos_similares PASSED [ 90%]
tests/test_spec_007_triage_agent.py::test_bdd_busqueda_vacia_o_fallida_no_aborta PASSED [ 90%]
tests/test_spec_007_triage_agent.py::test_bdd_fallback_ante_fallo_o_ausencia_de_credenciales PASSED [ 91%]
tests/test_spec_007_triage_agent.py::test_bdd_paridad_multi_adaptador_rest_cli_mcp PASSED [ 92%]
tests/test_spec_007_triage_agent.py::test_factory_con_clave_compone_el_agente PASSED [ 92%]
tests/test_spec_007_triage_agent.py::test_factory_sin_clave_compone_el_clasificador_de_reglas PASSED [ 93%]
tests/test_spec_007_triage_agent.py::test_rule_based_classifier_marca_la_estrategia_segun_modo PASSED [ 94%]
tests/test_week3_mcp_and_dedup_agent.py::test_doble_semantico_cumple_el_puerto_y_ordena_por_similitud PASSED [ 95%]
tests/test_week3_mcp_and_dedup_agent.py::test_bdd_duplicado_parafraseado_se_detecta_con_el_grafo PASSED [ 95%]
tests/test_week3_mcp_and_dedup_agent.py::test_bdd_falso_positivo_semantico_de_redis_se_rechaza PASSED [ 96%]
tests/test_week3_mcp_and_dedup_agent.py::test_bdd_sin_candidatos_cortocircuita_sin_invocar_al_modelo PASSED [ 97%]
tests/test_week3_mcp_and_dedup_agent.py::test_bdd_fallo_del_modelo_degrada_al_heuristico PASSED [ 97%]
tests/test_week3_mcp_and_dedup_agent.py::test_bdd_mcp_create_incident_clasifica_persiste_e_indexa PASSED [ 98%]
tests/test_week3_mcp_and_dedup_agent.py::test_bdd_mcp_search_similar_incidents_usa_similitud_coseno PASSED [ 99%]
tests/test_week3_mcp_and_dedup_agent.py::test_ruff_check_src_sin_errores_de_fronteras_hexagonales PASSED [100%]
======================= 142 passed, 17 warnings in 3.06s =======================
```

### 3.2 Conexión `/mcp` y Respuestas en Conversación Separada de OpenCode

Mecanismo de conexión del servidor `incidentops` con PostgreSQL + clave en esta sesión (el daemon
no hereda el `.env` del cliente y `{env:...}` interpolaba vacío): se sustituyeron temporalmente los
placeholders `{env:...}` de `.opencode/opencode.jsonc` por los valores literales de `.env`, el
hot-reload de OpenCode respawneó el MCP, se ejecutaron los casos y se restauró el archivo con
`git checkout` — `git diff` confirmó cero rastro del secreto. La conexión quedó verificada por
`check_health`:

```text
tools.incidentops.check_health()
→ {"status": "ok", "database": "connected"}
```

Extractos reales de las respuestas JSON por MCP (Casos 2–6):

```text
# Caso 2 — create_incident (parafraseado, sin "502"/"urgente"; enlazado como duplicado del Caso 1)
{"incident_id": "CASO-2-MCP", "title": "Checkout caído sin palabras clave",
 "component": "payments-gateway", "severity": "P0", "status": "OPEN",
 "recommended_team": "Backend-Core", "duplicate_group_key": "payments-gateway:http-502-outage",
 "rationale": "La facturación está totalmente caída afectando a todos los clientes que intentan
 finalizar sus compras, lo cual bloquea el flujo crítico de ingresos en producción.",
 "consistency_ratio": 1, "created_at": "2026-12-01T15:58:18.012948",
 "is_duplicate": true,
 "duplicate_of": ["INC-922F6179", "INC-3202", "CASO-1-MCP", "INC-9C438AA8", "INC-3201"],
 "triage_strategy": "langgraph_agent",
 "similar_incident_ids": ["INC-922F6179", "INC-3202", "CASO-1-MCP"]}

# Caso 3 — triage_incident (cuenta bloqueada "hoy"): corrida del agente (vía CLI, misma factory)
{"incident_id": "CASO-3", "severity": "P3", "component": "auth-identity",
 "recommended_team": "Security-IAM", "duplicate_group_key": "auth-identity:account-lockout",
 "rationale": "El incidente es un caso individual de un usuario bloqueado tras intentos fallidos
 de acceso, sin impacto masivo en producción ni brecha de seguridad sistémica, por lo que
 corresponde a P3.", "consistency_ratio": 1.0, "strategy": "langgraph_agent",
 "similar_incident_ids": ["INC-3202", "INC-3201", "INC-9C438AA8"]}

# Caso 3 — misma llamada por MCP con fallo transitorio del LLM: degradación en vivo al respaldo
{"incident_id": "CASO-3-MCP", "severity": "P3", "component": "infra-certificates",
 "recommended_team": "Platform-SRE", "duplicate_group_key": "infra-certificates:tls-certificate-expiry",
 "rationale": "P3 por gestión de certificados en infra-certificates asignada a Platform-SRE.",
 "consistency_ratio": 1, "strategy": "heuristic_fallback",
 "similar_incident_ids": ["CASO-1-MCP", "CASO-2-MCP", "INC-3202"]}

# Caso 4 — triage_incident (IDOR cross-tenant sin "urgente"/"502")
{"incident_id": "CASO-4-MCP", "severity": "P0", "component": "reporting-api",
 "recommended_team": "Security-IAM", "duplicate_group_key": "reporting-api:idor-cross-tenant-exposure",
 "rationale": "Se trata de una brecha de seguridad activa por IDOR que expone datos financieros de
 otras empresas, lo cual constituye un impacto crítico en producción.",
 "consistency_ratio": 1, "strategy": "langgraph_agent", "similar_incident_ids": []}

# Caso 5 — triage_incident (cobro en carrito; RAG con el historial real de pgvector)
{"incident_id": "CASO-5-MCP", "severity": "P0", "component": "payments-gateway",
 "recommended_team": "Backend-Core", "duplicate_group_key": "payments-gateway:http-502-outage",
 "rationale": "El incidente reporta una caída total en el flujo crítico de ingresos (cobros en el
 carrito y checkout) que afecta a todos los clientes retail, lo cual clasifica como P0 de acuerdo
 con el impacto real en la facturación y la consistencia con los incidentes históricos similares.",
 "consistency_ratio": 1, "strategy": "langgraph_agent",
 "similar_incident_ids": ["INC-922F6179", "INC-3202", "CASO-2-MCP"]}

# Caso 6a — MCP sin GEMINI_API_KEY (daemon sin .env; PostgreSQL conectado, baseline determinista)
{"incident_id": "MCP-SONDA", "severity": "P3", "component": "infra-certificates",
 "recommended_team": "Platform-SRE", "duplicate_group_key": "infra-certificates:tls-certificate-expiry",
 "rationale": "P3 por gestión de certificados en infra-certificates asignada a Platform-SRE.",
 "consistency_ratio": 1, "strategy": "heuristic", "similar_incident_ids": []}

# Caso 6b — degradación en runtime con proveedor caído (fallo SSL real, vía CLI; exit 0)
incidentops.triage: clasificación con LLM no disponible: ConnectError('[SSL: UNEXPECTED_EOF_WHILE_READING] ...')
{"incident_id": "CASO-2", "severity": "P0", "component": "payments-gateway",
 "recommended_team": "Backend-Core", "duplicate_group_key": "payments-gateway:http-502-outage",
 "rationale": "P0 por caída total del flujo crítico de cobros con error HTTP 502 en payments-gateway
 que bloquea las transacciones de los clientes.", "consistency_ratio": 1.0,
 "strategy": "heuristic_fallback",
 "similar_incident_ids": ["INC-922F6179", "INC-3202", "INC-9C438AA8"]}
```

**Nota sobre el entorno (permanente):** para que el MCP herede PostgreSQL + clave sin editar
`opencode.jsonc`, reiniciar el servicio desde un shell con el entorno cargado
(`set -a; source .env; set +a; opencode service restart`), teniendo en cuenta que interrumpe las
sesiones activas y que la suite de pruebas debe correrse **sin** esas variables (ver §3.1).
