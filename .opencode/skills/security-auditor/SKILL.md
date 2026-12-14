---
name: security-auditor
description: Auditoría de seguridad de módulos y agentes de IncidentOps (STRIDE + OWASP Top 10 / OWASP Top 10 para LLM). Úsalo al auditar fronteras de confianza, APIs, servidores MCP o prompts, al reportar hallazgos con vector/severidad/escenario de abuso, o al proponer entradas maliciosas para validar el sistema antes y después de remediar (Eval-Driven Development). Define dónde viven las mitigaciones según la arquitectura hexagonal y qué señales delatan pruebas engañosas.
---

# Auditoría de seguridad en IncidentOps

Este skill guía a un agente de IA para auditar **cualquier módulo o agente** del proyecto de forma
general y reutilizable: fronteras de confianza, APIs HTTP, servidores MCP, prompts y flujos con
LLM. El objetivo es doble: encontrar debilidades y demostrarlas con evidencia ejecutable.

## 1. Alcance y marcos de análisis

- Audita el objetivo contra **STRIDE** (Spoofing, Tampering, Repudiation, Information
  Disclosure, Denial of Service, Elevation of Privilege) y el **OWASP Top 10**; si el módulo
  involucra LLMs o agentes, añade el **OWASP Top 10 para LLM Applications**, con atención
  explícita a:
  - **Prompt Injection directa e indirecta**: instrucciones hostiles en `raw_text` del usuario
    (directa) o en contenido recuperado del almacén semántico que el agente consume como
    contexto (indirecta).
  - **Exposición de secretos y de errores**: claves (`GEMINI_API_KEY`, `DATABASE_URL`) filtradas
    en logs, respuestas o mensajes de excepción que llegan al cliente.
  - **Excessive Agency**: agentes con permisos, autonomía o efectos secundarios (escritura,
    borrado, llamadas a herramientas) más amplios de lo que la tarea justifica.
- Recorre cada frontera de confianza en orden: entrada del usuario → adaptador primario (HTTP,
  CLI, MCP) → aplicación → dominio → adaptadores de salida (SQLite, PostgreSQL, pgvector,
  agentes LangGraph). Pregunta en cada frontera: ¿quién llama?, ¿qué puede inyectar?, ¿qué
  puede leer o ejecutar de más?

## 2. Reporte estructurado de hallazgos

Cada hallazgo se reporta con estos campos obligatorios:

- **Vector**: categoría STRIDE y/o ítem OWASP (p. ej. "Information Disclosure + LLM02").
- **Severidad**: crítica | alta | media | baja, justificada por impacto y explotabilidad.
- **Archivo/ubicación**: ruta y símbolo exactos (`src/adapters/inbound/mcp_server.py`,
  `IncidentService.create_incident`).
- **Escenario de abuso**: narrativa concreta de cómo un atacante lo explota (paso a paso).
- **Mitigación recomendada**: respetando la arquitectura por capas (ADR-003):
  - `src/domain/` puro: solo stdlib, sin frameworks, sin conocimiento de transporte ni de LLMs.
  - `src/application/`: solo dominio + stdlib; validación de entrada y reglas de negocio.
  - `src/adapters/` hacia dentro: `src/adapters/outbound/` y `src/adapters/inbound/` traducen
    y aíslan el mundo exterior.
  - Las mitigaciones de **saneamiento de prompts**, **delimitación XML** de instrucciones vs.
    datos, y **mínimo privilegio** viven en los **adaptadores**, nunca en el dominio. Si una
    mitigación exige importar algo en `src/domain/` o `src/application/`, está mal ubicada.

## 3. Escenarios de abuso y ciclo Eval-Driven Development

- Propón escenarios de abuso **concretos y ejecutables**: entradas maliciosas (payloads de
  inyección, IDs ajenos, textos que exceden límites, referencias temporales imposibles) o
  acciones no autorizadas (acceso a incidentes de otro tenant, escrituras no permitidas).
- Cada escenario alimenta el ciclo de **Eval-Driven Development**:
  1. **RED**: construye la suite adversarial con los escenarios; contra el sistema actual debe
     fallar o exponer el hallazgo (evidencia del problema).
  2. **GREEN**: remedia con la mitigación ubicada en la capa correcta.
  3. **Antes vs. Después**: re-evalúa y compara ambas corridas, verificando que los controles
     benignos (los 10 casos canónicos, la suite BDD) **no se rompan por over-blocking**. Una
     mitigación que bloquea entradas legítimas es una regresión, no una corrección.

## 4. Señales de prueba engañosa en seguridad

- **Aserciones vacías**: pruebas que ejecutan el payload hostil pero no afirman nada sobre la
  respuesta (ni el rechazo esperado ni la ausencia del efecto). Si la suite adversarial puede
  pasar con el sistema vulnerable, no está probando nada.
- **Mocks que reemplazan la lógica bajo prueba**: dobles que "sanan" la entrada antes de que
  el código real la vea, o que devuelven siempre la respuesta segura. El doble de prueba debe
  sustituir la *dependencia* (almacén, LLM), nunca la *defensa* que se está validando.
- Otras señales: probar solo el camino feliz del ataque, ignorar el caso indirecto (contenido
  recuperado), o afirmar sobre el mensaje de error exacto en vez del efecto de seguridad.

## Referencias

- OWASP Top 10 para LLM: https://genai.owasp.org/llm-top-10/
- OWASP Threat Modeling / STRIDE: https://owasp.org/www-community/Threat_Modeling
- Anthropic, Building Effective Agents: https://www.anthropic.com/engineering/building-effective-agents
