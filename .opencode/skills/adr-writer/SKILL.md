---
name: adr-writer
description: Estándar estricto de ADRs de IncidentOps (plantilla MADR de docs/adr/000-template.md). Úsalo al tomar o registrar cualquier decisión arquitectónica estructural: redactar un ADR nuevo, comparar opciones de motor/runtime/topología, o marcar un ADR existente como reemplazado. Define la plantilla obligatoria, la regla de una sola decisión por archivo, el registro append-only y qué está prohibido (criterios BDD de spec.md, listas de tareas de plan.md, diagramas de flujo algorítmico).
---

# Redacción de ADRs en IncidentOps

Los ADRs de este repositorio registran decisiones arquitectónicas **estructurales y difíciles de
revertir**. La constitución (`.specify/memory/constitution.md`, Gobernanza) exige ADR previo para
incorporar un motor de persistencia nuevo o contradecir una restricción vigente; este skill define
el estándar de redacción.

## 1. Plantilla obligatoria

- Parte de `docs/adr/000-template.md` (MADR estricto) y no alteres su jerarquía de secciones:
  1. Contexto y Problema
  2. Opciones Consideradas
  3. Decisión Arquitectónica
  4. Consecuencias y Trade-offs
- Metadatos obligatorios al inicio: **Estado** (Propuesto | Aceptado | Reemplazado por ADR-XXX),
  **Fecha** (ISO 8601), **Autor(es)** y **Reemplaza a** / **Reemplazado por** (opcionales).
- **Prohibido** añadir secciones o metadatos ajenos a la plantilla:
  - Sin "Componentes Afectados" con enlaces frágiles a archivos (envejecen y mienten).
  - Sin viñetas tácticas de comandos (`uv run ...`, `docker ...`): eso vive en `AGENTS.md`,
    `plan.md` o `tasks.md`, no en el registro de decisiones.

## 2. Una sola decisión por archivo, registro inmutable

- Cada ADR documenta **exactamente una** decisión arquitectónica estructural y difícil de
  revertir. Si el input contiene dos decisiones ortogonales, divídelo en dos ADRs.
- Numeración secuencial: `docs/adr/NNN-slug-descriptivo.md` (NNN = siguiente número libre).
- El registro es **append-only**: nunca reescribas un ADR aceptado. El único cambio permitido
  sobre un ADR existente es la transición de estado a "Reemplazado por ADR-XXX" (y, si aporta,
  una nota breve fechada de aplicación). Corregir un ADR propio aún en estado **Propuesto** está
  permitido mientras no haya sido implementado.
- Un ADR nuevo que contradice o relaja una restricción de uno anterior **debe** señalarlo en
  **Reemplaza a**, distinguiendo reemplazo *total* de *parcial* (qué parte de la decisión anterior
  sigue vigente).

## 3. Opciones consideradas

- Compara **al menos 2 opciones arquitectónicas reales** con ventajas y desventajas auténticas.
  Una opción real es una que un ingeniero competente defendería en esta codebase; las opciones de
  relleno (*strawmen*) que solo existen para perder están prohibidas.
- Las opciones se evalúan contra las restricciones vigentes (constitución, ADRs previos, stack
  declarado en `AGENTS.md`), no en el vacío. Si una opción exige enmendar la constitución,
  dilo explícitamente.

## 4. Diagrama Mermaid (opcional, solo estructural)

- Incluye un diagrama **solo si** clarifica fronteras, capas o topología de componentes.
- Nunca diagramas de flujo `if/else` algorítmicos: los ADRs registran estructura, no algoritmos.

## 5. Qué NO va en un ADR

- **Prohibido duplicar criterios funcionales o escenarios BDD** de `spec.md`: el ADR decide la
  estructura, no especifica comportamiento observable.
- **Prohibido copiar listas de archivos o tareas** de `plan.md` / `tasks.md`: el plan es táctico
  y cambia; el ADR es estructural y permanece.
- Nada de prosa genérica de relleno: cada párrafo debe aportar contexto, restricción, opción o
  consecuencia verificable.

## 6. Estilo

- Prosa, `rationale` y mensajes en español; identificadores y claves de dominio en inglés
  (`DATABASE_URL`, `psycopg`, `IncidentRepositoryPort`).
- Fechas ISO 8601. Líneas de menos de ~100 caracteres. Sin espacios finales.
- **Consecuencias y Trade-offs** separa lo positivo de los costos asumidos; un buen ADR reconoce
  qué se pierde al decidir, no solo qué se gana.

## Referencias

- Plantilla: `docs/adr/000-template.md`.
- Constitución: `.specify/memory/constitution.md` (Gobernanza y enmiendas).
- Ejemplos vigentes: `docs/adr/001` (optimización con verificación exigible),
  `docs/adr/003` (arquitectura hexagonal).
