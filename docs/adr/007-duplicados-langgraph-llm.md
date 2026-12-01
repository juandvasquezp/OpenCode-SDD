# ADR-007: Detección de duplicados con un grafo de estados y verificación por LLM
- **Estado**: Aceptado
- **Fecha**: 2026-12-01
- **Autor(es)**: Equipo de Plataforma / Ingeniería IncidentOps
---
## 1. Contexto y Problema
La creación de incidentes avisa duplicados comparando la clave determinista
`duplicate_group_key`. Con la búsqueda vectorial de ADR-006 ya disponible, recuperar incidentes
parecidos es posible, pero la similitud coseno no decide: dos reportes del mismo componente pueden
compartir vocabulario sin compartir la falla, y dos redacciones distintas de la misma caída pueden
quedar por debajo de un umbral estricto. Hace falta un paso que interprete la evidencia y descarte
falsos positivos.

La decisión es estructural porque introduce razonamiento probabilístico dentro de una operación
que hoy es determinista (`create_incident`), añade una dependencia de orquestación (`langgraph`) y
un proveedor de chat externo, y establece una política de degradación que afecta a todos los
adaptadores primarios. Revertirla obliga a reescribir el flujo de creación y su contrato de aviso.

Restricciones vigentes que acotan la elección: el dominio no conoce LLM ni grafos (ADR-003); el
caso de uso depende de puertos, no de adaptadores; la suite debe pasar sin red ni credenciales; y
la constitución §1.4 exige que los mismos casos produzcan idénticas salidas, lo que obliga a que el
camino determinista siga siendo el default y el fallback.
---
## 2. Opciones Consideradas
1. **Opción A — Grafo de estados explícito con verificación estructurada y fallback heurístico**:
- *Ventajas*: el flujo queda declarado como estados y transiciones (recuperar, verificar, degradar)
  en vez de disperso en condicionales; el cortocircuito sin candidatos evita toda llamada al
  modelo; la salida estructurada acota la respuesta a un subconjunto de candidatos; el fallback
  garantiza que el registro nunca dependa de la disponibilidad del proveedor; el adaptador
  completo queda tras `DuplicateDetectorPort`, así que el caso de uso no cambia de forma.
- *Desventajas*: dependencia nueva de orquestación y de un proveedor de chat con costo, latencia y
  cuota; el resultado deja de ser reproducible cuando el detector con LLM está activo; hay que
  probar cuatro caminos (cortocircuito, verificación, fallback por almacén y fallback por modelo);
  el prompt y el esquema de salida se convierten en código de producción que debe mantenerse.

2. **Opción B — Función de adaptador sin grafo: recuperar, llamar al modelo y capturar errores**:
- *Ventajas*: una sola dependencia menos; menos superficie de API que aprender y mantener; el flujo
  cabe en una función y se lee de arriba abajo.
- *Desventajas*: las transiciones (sin candidatos, error del almacén, error del modelo) terminan en
  condicionales anidados dentro de una función, exactamente la estructura que el hito pide hacer
  explícita; no hay punto natural para observar o extender el flujo (por ejemplo, añadir un nodo de
  reconciliación); y la prueba de las transiciones se acopla a detalles de implementación.

3. **Opción C — Similitud léxica local (difflib u otra) sin modelo ni grafo**:
- *Ventajas*: determinista, sin dependencias ni credenciales, sin costo ni latencia; la suite no
  necesita dobles del modelo; el comportamiento sería reproducible entre ejecuciones.
- *Desventajas*: mide solapamiento de cadenas, no significado: no reconoce sinónimos ni paráfrasis,
  que es justo el caso que motiva el hito; es sensible a idioma, abreviaturas y longitud; y no
  aporta ninguna capacidad de razonamiento sobre la causa raíz, por lo que el falso positivo por
  componente compartido seguiría sin resolverse.
---
## 3. Decisión Arquitectónica
Se elige la **Opción A**: un adaptador secundario que implementa `DuplicateDetectorPort` con un
`StateGraph` de tres nodos —recuperación semántica, verificación por LLM y fallback heurístico— y
dos aristas condicionales. Sin candidatos el grafo termina sin invocar al modelo; con candidatos el
modelo responde con un esquema estructurado que solo puede confirmar identificadores ya
recuperados; ante cualquier excepción, timeout o falta de credencial el grafo transita al nodo
heurístico, que reproduce la consulta determinista por `duplicate_group_key`.

```mermaid
flowchart LR
    SVC["IncidentService.create_incident"] --> DP["DuplicateDetectorPort"]
    DP --> LG["LangGraphDuplicateDetector<br/>(outbound)"]
    LG --> S1["retrieve_candidates"] --> R1{"route_after_retrieval"}
    R1 -->|sin candidatos| END1(["fin: semantic_short_circuit"])
    R1 -->|error del almacén| FB["fallback_heuristic"]
    R1 -->|con candidatos| V["verify_duplicates"]
    V --> R2{"route_after_verification"}
    R2 -->|veredicto| END2(["fin: semantic_llm_verification"])
    R2 -->|error o sin clave| FB
    FB --> END3(["fin: heuristic_fallback"])
    LG --> SS["IncidentSemanticSearchPort<br/>(ADR-006)"]
    LG --> LLM["ChatGoogleGenerativeAI<br/>(salida estructurada)"]
```

El punto de composición solo cablea este detector con PostgreSQL vectorial y credencial presente; en
cualquier otro caso inyecta el heurístico, de modo que el desarrollo, las pruebas y el modo SQLite
conservan el comportamiento determinista anterior. La indexación del incidente recién creado es un
efecto secundario tolerante a fallos: un error de cuota o red se registra en `stderr` y no revierte
el registro. El payload de creación no cambia: la estrategia es diagnóstico interno del adaptador,
no contrato de transporte.
---
## 4. Consecuencias y Trade-offs
- **Positivas**: el flujo de decisión queda explícito y probado por caminos; el costo del modelo se
  acota a los casos con evidencia semántica; un fallo del proveedor degrada a una decisión
  determinista en lugar de bloquear la operación; la frontera se mantiene porque el caso de uso
  solo conoce el puerto.
- **Negativas / Trade-offs**: con el detector con LLM activo la decisión deja de ser reproducible,
  así que la invariante de determinismo de la constitución solo se sostiene en el camino por
  defecto y en el fallback; se asumen costo por token, latencia adicional en el registro y
  dependencia de la cuota del proveedor; el prompt y el esquema de salida requieren mantenimiento y
  revisión cuando cambie el modelo; y la calidad de la recuperación hereda los límites de ADR-006
  (dimensión fija y umbral de similitud).
