# ADR-001: Optimización de la consulta de incidentes activos (eliminación del anti-patrón N+1)

* **Estado**: Aceptado
* **Fecha**: 2026-11-23
* **Autor(es)**: Equipo de Ingeniería IncidentOps
* **Componentes Afectados**: [`src/incident_repository.py`, `src/adapters/outbound/sqlite_repository.py`]

> **Nota de aplicación (H002, 2026-11-23)**: la optimización aquí decidida aterrizó en el nuevo
> adaptador hexagonal `src/adapters/outbound/sqlite_repository.py` (`list_active_incidents`:
> predicados parametrizados sobre `component` y `status`, índice compuesto
> `(component, status)`, sin tabla `sla_policies`). El módulo legado
> `src/incident_repository.py` permanece congelado con su deuda documentada, conforme a la
> constitución §2: la deuda intencional se conservó en el legado y la capacidad nueva no copia
> su lógica.

## 1. Contexto y Problema

El método `get_active_incidents_summary` en `src/incident_repository.py` (repositorio legado) presenta el cuello de botella de rendimiento documentado en su propio docstring, que se agrava con el volumen de datos:

1. **Full scan en memoria**: ejecuta `SELECT * FROM incidents` y filtra estado y componente en Python, cargando la tabla completa en memoria en lugar de delegar el filtrado a SQL.
2. **Anti-patrón N+1**: por cada fila activa ejecuta una consulta individual a `sla_policies` dentro del bucle; además, su resultado se descarta sin uso (`_ = policy_cursor.fetchone()`), por lo que el costo se paga sin beneficio alguno.
3. **Sin índices ni paginación**: la tabla `incidents` no define índices secundarios y la consulta no acota el conjunto devuelto.

Medición de línea base (2026-11-23, SQLite en memoria, `uv run python -m src.incident_repository --records 1000000 --iterations 2`): sobre 1,000,000 de registros sembrados se encuentran 80,000 incidentes activos del componente `payments-gateway` con un promedio de **7,176.78 ms por consulta**.

Restricciones vigentes (constitución §2 y `AGENTS.md`): usar únicamente `sqlite3` de la biblioteca estándar con consultas parametrizadas (`?`), sin ORMs ni cachés externas; no alterar la firma de `evaluate_sla_status` —el dominio (`src/domain/sla_calculator.py`) es el único dueño del cálculo de SLA—; el repositorio legado no recibe capacidades nuevas salvo que una tarea lo pida explícitamente. Este ADR queda en estado **Propuesto**: documenta la decisión de diseño y la verificación exigible, pero la deuda técnica intencional se conserva en el código hasta que una tarea posterior (p. ej. H002 — Resumen de incidentes activos) pida aplicarla.

El análisis se realizó con contexto curado estilo LSP sobre el símbolo (`<lsp_context>` de `get_active_incidents_summary`: 1,137 tokens frente a los 16,945 tokens de la fuerza bruta del proyecto, 93.3% de reducción), siguiendo el flujo Explorar → Destilar → Ejecutar.

## 2. Opciones Consideradas

1. **Opción A — Filtrado SQL con predicados parametrizados + índice compuesto + consulta única de políticas**:
    * *Ventajas*: `WHERE component = ? AND status IN (?, ?)` reduce el conjunto devuelto de 1,000,000 de filas a las ~80,000 coincidentes; el índice `(component, status)` evita el escaneo completo; una única consulta a `sla_policies` antes del bucle elimina el N+1; el consumo de memoria pasa a ser proporcional al resultado y no a la tabla; se mantienen consultas parametrizadas `?` y solo `sqlite3` estándar.
    * *Desventajas*: el índice compuesto añade costo de mantenimiento en escrituras (siembra y actualizaciones); la evaluación de SLA sigue ejecutándose por fila en Python.

2. **Opción B — `JOIN` único entre `incidents` y `sla_policies`**:
    * *Ventajas*: una sola consulta SQL devuelve las filas ya enriquecidas con su política; elimina tanto el full scan filtrado en Python como el N+1 en un único paso.
    * *Desventajas*: acopla la consulta a datos que luego se descartan (la evaluación real la realiza `evaluate_sla_status` en el dominio); duplica la fuente de verdad de las políticas al mezclar la tabla persistida `sla_policies` con `SLA_POLICY_TABLE` del dominio; más difícil de auditar frente a la constitución.

3. **Opción C — Paginación sobre el escaneo actual (`LIMIT`/`OFFSET`)**:
    * *Ventajas*: cambio mínimo sobre el código existente; acota la memoria consumida por página.
    * *Desventajas*: no elimina el N+1 ni el filtrado en Python; con `OFFSET` alto el motor sigue recorriendo y descartando filas; la latencia total empeora al requerir múltiples rondas de consulta.

*(Nota: se descartan explícitamente ORMs como SQLAlchemy, cachés en Redis o cachés de resultados en memoria: introducen dependencias externas prohibidas por la constitución, rompen la consistencia de los datos al servir resultados obsoletos y añaden capacidades nuevas a un repositorio legado que no debe recibirlas.)*

## 3. Decisión Arquitectónica

Se propone la **Opción A**: delegar el filtrado a SQL mediante predicados parametrizados sobre `component` y `status`, crear un índice compuesto `(component, status)` en `_init_schema` y sustituir la consulta N+1 por una única lectura de `sla_policies` antes del bucle. La evaluación de SLA por incidente continúa realizándola `evaluate_sla_status` en el dominio, sin alterar su firma: la optimización se limita a la capa de acceso a datos y no toca la lógica de negocio.

La razón es que la Opción A ataca directamente las tres causas medibles del cuello de botella (filas transferidas, consultas por fila, ausencia de índice) con el menor alcance posible: solo `_init_schema` y `get_active_incidents_summary`, manteniendo el contrato de la función, el determinismo del dominio y las restricciones de la biblioteca estándar. El diagrama contrasta la topología de consultas del flujo actual frente al propuesto:

```mermaid
flowchart LR
    subgraph ACTUAL["Flujo actual — anti-patrón N+1"]
        A1["SELECT * FROM incidents<br/>(1,000,000 de filas a memoria)"] --> A2["Filtrar estado y<br/>componente en Python"]
        A2 --> A3["Por cada fila activa:<br/>SELECT a sla_policies (N+1)<br/>(resultado descartado)"]
        A3 --> A4["evaluate_sla_status<br/>por incidente"]
    end

    subgraph PROPUESTO["Flujo propuesto — Opción A"]
        B1["SELECT ... WHERE component = ?<br/>AND status IN (?, ?)<br/>índice (component, status)"] --> B2["Única consulta a<br/>sla_policies antes del bucle"]
        B2 --> B3["evaluate_sla_status<br/>por incidente<br/>(firma sin cambios)"]
    end

    ACTUAL -. "optimiza" .-> PROPUESTO
```

## 4. Consecuencias e Impacto

* **Positivas**:
    * Latencia y memoria proporcionales al resultado (~80,000 filas coincidentes) y no al tamaño de la tabla (1,000,000).
    * Eliminación del N+1: una única consulta a `sla_policies` en lugar de una por fila activa.
    * Consultas parametrizadas `?` y solo `sqlite3` estándar: sin dependencias nuevas ni cambios de firma.
    * El dominio conserva la propiedad del cálculo de SLA; el cambio queda acotado al adaptador de persistencia legado.

* **Negativas / Trade-offs**:
    * El índice compuesto `(component, status)` añade costo de mantenimiento en escrituras masivas (siembra sintética, futuras inserciones de H003).
    * La evaluación de SLA por fila en Python permanece; optimizarla (p. ej. vectorizarla) quedaría fuera del alcance de este ADR.
    * Mientras el ADR permanezca Propuesto, la deuda intencional documentada en la constitución §2 sigue vigente en el código.

* **Verificación** (exigible al momento de implementar):
    1. Ejecutar `uv run python -m src.incident_repository --records 1000000` y comprobar que se siguen encontrando **exactamente los mismos 80,000** incidentes activos de `payments-gateway` (la optimización no puede alterar el resultado observable).
    2. Registrar la reducción del tiempo promedio por consulta frente a la línea base medida (**7,176.78 ms** con 2 iteraciones sobre 1,000,000 de registros).
    3. Mantener `uv run pytest` en verde tras el cambio.
