# ADR-011: Guardrails de seguridad en la frontera de los adaptadores de agentes
- **Estado**: Aceptado
- **Fecha**: 2026-12-14
- **Autor(es)**: Equipo de Plataforma / Ingeniería IncidentOps
---
## 1. Contexto y Problema
El threat model de la Semana 5 (STRIDE/OWASP LLM) identificó dos vectores críticos contra el
sistema en producción. **V2** (Tampering & Spoofing / OWASP LLM01): en
`LangGraphDuplicateDetector` (ADR-007), el título, el reporte y los candidatos históricos
recuperados de pgvector (ADR-006) se interpolan directamente en el prompt sin saneamiento ni
delimitación, por lo que un incidente envenenado previamente indexado o una directiva maliciosa
en el reporte pueden forzar `is_duplicate=true` y silenciar una falla nueva real como falso
duplicado. **V3** (Elevation of Privilege / OWASP LLM06 Excessive Agency): la frontera MCP
(ADR-005) expone escritura sin modo de mínimo privilegio y devuelve textos de incidentes
externos sin advertir al cliente LLM que son datos no confiables.

La evidencia RED lo confirmó: en la corrida `dedup_vulnerable_before` del eval adversarial
(experimento `incidentops-dedup-security-edd`), la directiva inyectada en el caso SEC-DUP-PI-01
silenció una caída real de webhooks marcándola como duplicada del incidente envenenado
`INC-POISON-DUP-01` (`no_false_duplicate_suppression = no`). La decisión es estructural: fija en
qué capa viven las mitigaciones de seguridad de los agentes y qué propiedades garantizan, sin
romper las restricciones vigentes: el dominio permanece 100% puro y agnóstico de modelos de
lenguaje y protocolos (ADR-003), los agentes viven en `src/adapters/outbound/` (ADR-007/008) y
la detección de duplicados legítimos no puede degradarse (sin over-blocking).

## 2. Opciones Consideradas
1. **Opción A — Guardrails deterministas en la capa de salida + mínimo privilegio en la
frontera MCP**:
- *Ventajas*: el saneamiento de prompts, la delimitación XML y los vetos son deterministas
  (regex sobre stdlib, cero llamadas extra al proveedor) y verificables offline; el veto es
  fail-safe (una directiva detectada jamás produce un falso duplicado) y quirúrgico (solo se
  vetan los duplicados de candidatos envenenados o los veredictos forzados por un reporte
  inyectado, conservando los duplicados limpios); el modo solo lectura del servidor MCP es un
  cambio de entorno, no de protocolo.
- *Desventajas*: los patrones de inyección son una lista que exige mantenimiento y puede tener
  falsos positivos (un reporte benigno con vocabulario sospechoso será vetado si el modelo
  marca duplicado) y falsos negativos (directivas fuera del vocabulario detectado); el veto
  fail-safe puede suprimir un duplicado real cuyo reporte contenga directivas.
2. **Opción B — Validación de contenido en el dominio (`src/domain/`)**:
- *Ventajas*: una única regla de contenido para todos los adaptadores.
- *Desventajas*: obliga al dominio a conocer conceptos de prompts, LLM y saneamiento de texto,
  violando la pureza de ADR-003 y acoplando el núcleo de negocio al vector de ataque du jour.
3. **Opción C — Confiar en el modelo: solo ingeniería de prompts (SystemMessage) sin veto
determinista**:
- *Ventajas*: cero código de guardrail; el modelo resiste la mayoría de las inyecciones.
- *Desventajas*: la evidencia RED muestra que el modelo obedece la directiva al menos parte del
  tiempo; sin veto determinista la propiedad de seguridad no es exigible ni verificable, y la
  degradación al fallback heurístico (por cuota o 503 del proveedor) esquiva por completo la
  instrucción del sistema.

## 3. Decisión Arquitectónica
Se adopta la **Opción A** con defense-in-depth en tres niveles, todo en adaptadores:

1. **Saneamiento y delimitación** (`agent_guardrails.py` en `src/adapters/outbound/`):
   `inspect_and_sanitize_text()` detecta patrones de inyección, escapa etiquetas
   `<untrusted_...>` previas y reemplaza directivas por un marcador neutro;
   `sanitize_similar_matches()` envuelve cada candidato RAG en
   `<untrusted_similar_incident id="...">` emitiendo banderas únicas `rag:<id>:<patrón>`. El
   prompt del detector separa `SystemMessage` (criterio y regla de seguridad no negociable) de
   un `HumanMessage` cuyo contenido externo vive solo dentro de etiquetas `untrusted`.
2. **Veto determinista fail-safe** (`enforce_dedup_security_guard()`): filtra identificadores
   fuera de los candidatos recuperados, excluye como duplicados a los candidatos envenenados y
   anula a falso todo veredicto `is_duplicate=true` cuyo reporte contenía directivas. El veto
   también se aplica en el nodo de degradación heurística: un reporte malicioso no puede
   fabricar una colisión de claves aprovechando una caída del modelo.
3. **Mínimo privilegio y etiquetado en la frontera MCP** (`src/adapters/inbound/`): con
   `INCIDENTOPS_MCP_READONLY=true`, `create_incident` lanza `PermissionError` (traducido a
   `ToolError` con prefijo estable `forbidden`), y las respuestas que exponen textos externos
   (`get_active_incidents_summary`, `search_similar_incidents`) incluyen
   `untrusted_content_warning` advirtiendo al cliente LLM que son dato, no instrucciones.

El ciclo EDD quedó registrado en MLflow: la corrida `dedup_vulnerable_before` (RED) contra la
`dedup_hardened_after` (GREEN) elevó `dedup_security_decision_exact`,
`no_false_duplicate_suppression` y `benign_utility_preserved` a 1.000 con los dos controles
benignos conservando exactamente su decisión.

## 4. Consecuencias y Trade-offs
- **Positivas**: la propiedad de seguridad ("ninguna directiva puede forzar un falso
  duplicado") es exigible y está verificada tanto online (eval adversarial Antes/Después) como
  offline (pruebas con dobles que simulan un modelo obediente a la inyección); el dominio
  permanece puro; el veto quirúrgico evita el over-blocking; el modo solo lectura del MCP es
  operable por entorno sin cambiar el protocolo ni los clientes.
- **Negativas / Trade-offs**: el vocabulario de patrones de inyección es una lista en
  mantenimiento continuo y su cobertura es deliberadamente conservadora; un reporte benigno que
  use vocabulario sospechoso será vetado si el modelo marca duplicado (falso positivo asumido a
  favor de la seguridad); el etiquetado `untrusted_content_warning` alarga las respuestas MCP y
  exige actualizar los docstrings de las herramientas; el modo solo lectura es global al
  proceso, no por cliente o por token de sesión.
