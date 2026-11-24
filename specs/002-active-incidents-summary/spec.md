# Feature Specification: Resumen de incidentes activos (H002)

**Feature Branch**: `002-active-incidents-summary`

**Created**: 2026-11-23

**Status**: Draft

**Input**: User description: "Necesitamos consultar el resumen de incidentes actualmente activos
(OPEN e IN_PROGRESS) tanto por API HTTP como por CLI, indicando el total activo, cuántos
incumplieron su SLA y el detalle de cada incidente (título, componente, severidad, estado, minutos
transcurridos y si requiere escalamiento), permitiendo filtrar opcionalmente por componente."

**Hito**: H002 — Resumen de incidentes activos (`docs/ROADMAP.md`)

## Clarifications

### Session 2026-11-23

- Q: ¿Debe el resumen tratar también como activos los incidentes en estado `ESCALATION_REQUIRED`? → A: Sí: activos = `OPEN`, `IN_PROGRESS` y `ESCALATION_REQUIRED` (todo lo no resuelto del vocabulario); solo `RESOLVED` queda excluido.
- Q: ¿Debe el detalle de cada incidente activo incluir su identificador único? → A: Sí: cada elemento del detalle incluye `incident_id` además de título, componente, severidad, estado, minutos transcurridos y escalamiento.
- Q: ¿Cómo debe comparar el filtro por componente el valor recibido con el componente del incidente? → A: Coincidencia exacta e insensible a mayúsculas (`Database` = `database`); sin subcadenas ni patrones.
- Q: ¿Qué interfaces exponen el resumen? → A: HTTP `GET /api/v1/incidents/summary` con query parameter opcional `component`; CLI con subcomando `summary [--component ...] [--reference-time ...]`.
- Q: ¿Qué responde la consulta cuando no hay incidentes activos o no hay coincidencias para el componente? → A: `200 OK` con JSON válido: `total_active=0`, `breached_count=0`, `incidents=[]`; nunca un error.
- Q: ¿Cómo se fija el tiempo de referencia de la evaluación? → A: Parámetro opcional `reference_time` en ambas interfaces; si se omite, se usa el instante actual de la consulta; la evaluación es determinista para una referencia dada.
- Q: ¿Qué escenarios BDD definen la aceptación de la capacidad? → A: Cuatro escenarios canónicos en lenguaje de negocio: resumen global excluyendo `RESOLVED` (User Story 1), resumen filtrado por componente (User Story 3), caso vacío (User Story 1) y consulta equivalente por CLI (User Story 4).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Resumen de incidentes activos (Priority: P1)

Como responsable de operaciones, quiero consultar en una sola vista los incidentes actualmente
activos —cuántos son en total y cuántos ya incumplieron su SLA— para saber qué está vivo y qué
demanda atención inmediata.

**Why this priority**: Es el valor central del hito: sin el total de activos y el conteo de
incumplimientos no hay visión de operación. El resto de las historias depende de esta consulta.

**Independent Test**: Se puede probar por completo consultando el resumen sin filtro contra un
almacén con incidentes activos y resueltos, y verificando que solo los activos
(`OPEN`, `IN_PROGRESS` y `ESCALATION_REQUIRED`) aparecen y que el conteo de incumplidos coincide
con el detalle.

**Acceptance Scenarios**:

1. **Given** un almacén con incidentes en estados `OPEN`, `IN_PROGRESS`, `ESCALATION_REQUIRED`
   y `RESOLVED`, **When** consulto el resumen sin filtro, **Then** el total activo cuenta los
   `OPEN`, `IN_PROGRESS` y `ESCALATION_REQUIRED`, el detalle lista únicamente esos incidentes y
   ningún `RESOLVED` aparece.
2. **Given** un almacén sin incidentes activos (o sin coincidencias para el componente
   filtrado), **When** consulto el resumen, **Then** la consulta responde con éxito (`200 OK`
   en HTTP) con un JSON válido: `total_active=0`, `breached_count=0` y `incidents=[]`, sin
   error.
3. **Given** dos incidentes activos con SLA vencido y tres dentro de su SLA, **When** consulto el
   resumen, **Then** el conteo de incumplidos es 2 y exactamente esos dos incidentes quedan
   marcados como incumplidos en el detalle.

---

### User Story 2 - Detalle operativo con escalamiento (Priority: P2)

Como responsable de operaciones, quiero que el detalle de cada incidente activo muestre su
identificador, título, componente, severidad, estado, minutos transcurridos y si requiere
escalamiento, para decidir a qué incidente atender primero sin abrir otra herramienta.

**Why this priority**: El conteo sin detalle no permite actuar; el detalle con indicador de
escalamiento convierte el resumen en una herramienta de decisión operativa.

**Independent Test**: Se puede probar consultando el resumen de un almacén con incidentes activos
en distintas severidades y verificando que cada elemento del detalle incluye los siete campos y
que el indicador de escalamiento se activa según las reglas de SLA vigentes.

**Acceptance Scenarios**:

1. **Given** un incidente activo que aún no alcanza el umbral preventivo de su SLA, **When**
   consulto el resumen, **Then** su detalle muestra minutos transcurridos y no requiere
   escalamiento.
2. **Given** un incidente activo que alcanzó el umbral preventivo (75 % de su SLA) sin
   incumplirlo, **When** consulto el resumen, **Then** requiere escalamiento aunque su SLA siga
   vigente.
3. **Given** un incidente activo con SLA incumplido, **When** consulto el resumen, **Then**
   requiere escalamiento y figura en el conteo de incumplidos.

---

### User Story 3 - Filtro opcional por componente (Priority: P3)

Como responsable de operaciones, quiero acotar la consulta a un componente, para responder
"¿qué está activo en este componente?" sin recorrer el detalle completo.

**Why this priority**: Amplía la consulta base; el resumen global ya entrega valor sin el filtro.

**Independent Test**: Se puede probar consultando el resumen con y sin filtro sobre el mismo
almacén y verificando que el filtro reduce el detalle y que los totales se recalculan sobre el
subconjunto.

**Acceptance Scenarios**:

1. **Given** incidentes activos de varios componentes, **When** consulto el resumen filtrando
   por un componente con incidentes, **Then** el detalle solo contiene incidentes de ese
   componente y los totales corresponden al subconjunto.
2. **Given** un filtro por componente sin incidentes activos coincidentes, **When** consulto el
   resumen, **Then** obtengo total 0 y detalle vacío, sin error.
3. **Given** un filtro con valor vacío o de solo espacios, **When** consulto el resumen,
   **Then** la consulta es rechazada con un mensaje de validación claro.
4. **Given** incidentes activos del componente `database`, **When** consulto el resumen
   filtrando por `DATABASE` (mayúsculas distintas), **Then** la coincidencia exacta e insensible
   a mayúsculas devuelve esos mismos incidentes.

---

### User Story 4 - Paridad entre web y terminal (Priority: P2)

Como usuaria de IncidentOps, quiero obtener exactamente el mismo resumen consultándolo desde la
API HTTP o desde la CLI, para confiar en que ambas interfaces reflejan la misma realidad
operativa.

**Why this priority**: La paridad es un principio del producto: ambas interfaces comparten el
mismo caso de uso y solo cambia la presentación; sin ella, los reportes divergen.

**Independent Test**: Se puede probar consultando el mismo almacén con la misma marca de
referencia desde ambas interfaces y comparando los totales y el detalle campo por campo.

**Acceptance Scenarios**:

1. **Given** el mismo almacén y la misma marca de tiempo de referencia, **When** consulto el
   resumen por HTTP (`GET /api/v1/incidents/summary`) y por CLI (`summary`), **Then** ambos
   devuelven los mismos totales y el mismo detalle.
2. **Given** un filtro por componente y una marca de tiempo de referencia, **When** los aplico
   en ambas interfaces (`component`/`reference_time` en HTTP; `--component`/`--reference-time`
   en CLI), **Then** ambas devuelven el mismo subconjunto.

---

### Edge Cases

- ¿Qué ocurre cuando el almacén no tiene incidentes activos? El resumen responde con éxito
  (`200 OK` en HTTP) y un JSON válido con total 0, 0 incumplidos y detalle vacío; nunca con
  error.
- ¿Cómo se maneja un filtro por componente sin coincidencias? Igual que el caso anterior:
  `total_active=0`, `breached_count=0`, `incidents=[]`, sin error.
- ¿Qué pasa si el filtro llega vacío o con solo espacios? La consulta se rechaza con un error de
  validación explícito del campo, sin resultado parcial ni silencioso.
- ¿El filtro distingue mayúsculas? No: la coincidencia es exacta e insensible a mayúsculas
  (`Database` = `database`).
- ¿Un incidente exactamente en el umbral preventivo (75 %) requiere escalamiento? Sí: el umbral
  se alcanza por igualdad o exceso, aunque el SLA no esté incumplido.
- ¿Un incidente con minutos transcurridos exactamente iguales a su máximo de resolución está
  incumplido? No: el incumplimiento es estricto; se marca al superarlo.
- ¿Aparece un incidente `ESCALATION_REQUIRED` en el resumen? Sí: es un estado activo y suele ser
  el caso más urgente; solo `RESOLVED` queda fuera.
- ¿Aparece un incidente `RESOLVED` en el resumen? Nunca: el resumen considera únicamente
  `OPEN`, `IN_PROGRESS` y `ESCALATION_REQUIRED`.
- ¿Dos consultas con la misma marca de referencia devuelven resultados distintos? No: el resumen
  es determinista para una marca de referencia dada.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: El sistema MUST exponer un resumen de incidentes activos que incluya el total de
  incidentes activos, cuántos de ellos incumplieron su SLA y el detalle de cada uno.
- **FR-002**: El resumen MUST considerar únicamente los incidentes en estado `OPEN`,
  `IN_PROGRESS` o `ESCALATION_REQUIRED`; todo incidente `RESOLVED` queda excluido de totales y
  detalle.
- **FR-003**: El detalle de cada incidente activo MUST incluir identificador único, título,
  componente, severidad, estado, minutos transcurridos y un indicador de si requiere
  escalamiento.
- **FR-004**: El sistema MUST calcular los minutos transcurridos, el incumplimiento y el
  escalamiento con las reglas de SLA vigentes: cobertura 24x7 para P0/P1, horario hábil
  (L–V 08:00–18:00) para P2/P3, incumplimiento estricto y escalamiento preventivo al 75 % o al
  incumplir.
- **FR-005**: El sistema MUST permitir filtrar opcionalmente el resumen por componente; sin
  filtro, el resumen cubre todos los incidentes activos, y con filtro los totales se recalculan
  sobre el subconjunto coincidente.
- **FR-006**: El sistema MUST rechazar un filtro por componente vacío o compuesto solo de
  espacios, con un mensaje de validación que identifique el campo.
- **FR-007**: El resumen MUST estar disponible por API HTTP (`GET /api/v1/incidents/summary`
  con query parameter opcional `component`) y por CLI (subcomando `summary` con opciones
  opcionales `--component` y `--reference-time`), devolviendo ambas interfaces los mismos
  totales y el mismo detalle para el mismo almacén y la misma marca de referencia.
- **FR-008**: El resumen MUST ser determinista: dada la misma marca de tiempo de referencia y el
  mismo filtro, produce siempre los mismos totales y el mismo detalle.
- **FR-009**: La validación de entradas MUST concentrarse en el caso de uso compartido; HTTP y
  CLI no replican reglas de negocio.
- **FR-010**: El resumen MUST ser de solo lectura: no registra, modifica ni resuelve incidentes;
  el registro persistente de incidentes queda para el hito siguiente (H003).
- **FR-011**: Ambas interfaces MUST aceptar una marca de tiempo de referencia opcional
  (`reference_time`); si se omite, se usa el instante actual de la consulta, y la evaluación de
  SLA siempre recibe una referencia explícita.

### Key Entities *(include if feature involves data)*

- **Resumen de incidentes activos**: vista de solo lectura compuesta por el total de incidentes
  activos (`total_active`), el total con SLA incumplido (`breached_count`) y el detalle de cada
  incidente activo (`incidents`). Se obtiene para una marca de tiempo de referencia y,
  opcionalmente, acotada a un componente.
- **Incidente activo (elemento del detalle)**: incidente en estado `OPEN`, `IN_PROGRESS` o
  `ESCALATION_REQUIRED` descrito por su identificador único, título, componente, severidad,
  estado, minutos transcurridos desde su creación según las reglas de SLA vigentes, y un
  indicador de escalamiento preventivo.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Una sola consulta basta para que un responsable de operaciones identifique qué
  está activo, qué incumplió su SLA y qué requiere escalamiento, sin consultar otra herramienta.
- **SC-002**: Consultar el mismo almacén con la misma marca de referencia desde web y desde
  terminal produce totales y detalle idénticos en el 100 % de los casos.
- **SC-003**: Los totales del resumen son consistentes con su detalle en el 100 % de las
  consultas: el conteo de activos y de incumplidos siempre coincide con los elementos listados.
- **SC-004**: El resumen sobre un almacén de 10.000 incidentes se obtiene en menos de 2 segundos
  en cualquiera de las dos interfaces.
- **SC-005**: El 100 % de los filtros por componente devuelven solo incidentes del componente
  solicitado, y el 100 % de los filtros vacíos es rechazado con un mensaje que identifica el
  campo.

## Assumptions

- H002 es estrictamente de solo lectura: consulta incidentes ya almacenados; el registro
  persistente de incidentes llega en H003 (decisión confirmada con el equipo).
- El filtro por componente es de coincidencia exacta e insensible a mayúsculas; no se admiten
  coincidencias parciales ni patrones.
- "Minutos transcurridos" son los minutos consumidos de SLA según las reglas vigentes del
  dominio: minutos de reloj para P0/P1 (cobertura 24x7) y minutos hábiles (L–V 08:00–18:00) para
  P2/P3. El indicador de escalamiento y el de incumplimiento se derivan de esos mismos minutos.
- El detalle se presenta en un orden determinista: por severidad de mayor a menor urgencia y,
  dentro de cada severidad, del más antiguo al más reciente.
- El escalamiento preventivo usa el umbral vigente del 75 % del SLA y aplica solo a incidentes
  no resueltos.
- La consulta es reproducible para una marca de tiempo de referencia dada: la evaluación de SLA
  siempre recibe una referencia explícita; las interfaces aceptan `reference_time` opcional
  (formato ISO 8601) y, si se omite, usan el instante actual de la consulta.
- Los campos del detalle usan las claves del vocabulario del dominio: `incident_id`, `title`,
  `component`, `severity`, `status`, `elapsed_minutes`, `requires_escalation`; los totales del
  resumen usan `total_active`, `breached_count` e `incidents`.
- La deuda técnica intencional de la consulta de resumen del código heredado se conserva: este
  hito no la optimiza (requeriría una tarea explícita).
- Fuera de alcance: autenticación, autorización, multi-tenancy, paginación, ordenamiento a
  medida, exportación y cualquier escritura sobre los incidentes.
