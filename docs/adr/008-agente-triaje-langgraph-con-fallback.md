# ADR-008: Agente de triaje con LangGraph y respaldo determinista tras un puerto
- **Estado**: Aceptado
- **Fecha**: 2026-12-01
- **Autor(es)**: Equipo de Plataforma / Ingeniería IncidentOps
- **Reemplaza a**: `ADR-003` y la constitución §1.2, **parcialmente**: la restricción de "motor de
  triaje exclusivamente determinista por reglas" queda reemplazada y las reglas pasan a ser el
  *baseline* y el mecanismo de respaldo tras `TriageClassifierPort`. Las fronteras hexagonales, la
  pureza del dominio y los vocabularios cerrados de ADR-003 siguen vigentes en su totalidad.
---
## 1. Contexto y Problema
La clasificación de triaje hoy es un motor de reglas literales ordenadas (`triage_rules.py`): gana
la primera regla cuyo patrón coincide con el texto. En clase ese motor falló de forma reveladora
ante reportes reales: un reporte parafraseado como el INC-3102 no activó ninguna regla porque el
vocabulario literal no cubría esa redacción; la palabra aislada "hoy" activó una regla por
coincidencia parcial produciendo un falso positivo; y un reporte de seguridad IDOR pasó sin
clasificación de seguridad porque el patrón literal no reconocía el término. Los patrones literales
no interpretan lenguaje: miden solapamiento de cadenas, no significado.

La decisión es estructural: mueve la operación central del producto (clasificar) desde una ruta
puramente determinista del dominio hacia una ruta probabilística tras un puerto, añade
orquestación (`langgraph`) y un proveedor de chat externo al flujo de triaje, y fija una política de
degradación que afecta a los tres adaptadores primarios. Revertirla obliga a reescribir el triaje
en REST, CLI y MCP.

Restricciones vigentes que acotan la elección: el dominio no conoce LLM ni grafos (ADR-003, hecho
vinculante por la constitución §2); la clasificación y sus vocabularios se definen una vez en el
dominio (§1.1) y fallan ruidosamente fuera del vocabulario (§1.4); la invariante §1.5 exige salidas
idénticas para los 10 casos canónicos, lo que obliga a que el camino determinista siga siendo el
default y el fallback; la búsqueda semántica ya existe tras `IncidentSemanticSearchPort` (ADR-006);
ADR-007 ya estableció el patrón de degradación para duplicados; y la suite debe pasar sin red ni
credenciales.
---
## 2. Opciones Consideradas
1. **Opción A — Reemplazar las reglas dentro del dominio, acoplando el SDK al núcleo**:
- *Ventajas*: una sola ruta de clasificación sin indirección de puerto; el agente reutiliza los
  tipos y vocabularios del dominio sin mapeos; menos módulos que mantener.
- *Desventajas*: `src/domain/` pasaría a importar `langchain_google_genai` y `langgraph`,
  contradiciendo ADR-003 y la constitución §2 en lo esencial (la pureza del dominio, no solo una
  regla de triaje); probar el dominio exigiría red, credenciales o dobles del SDK; la invariante
  §1.5 se rompe porque ninguna clasificación sería reproducible; y sin conexión o sin cuota no
  habría triaje en ningún canal. Exigiría enmendar la constitución mucho más profundamente.

2. **Opción B — `TriageClassifierPort` con agente en outbound y reglas como fallback**:
- *Ventajas*: el dominio permanece puro y determinista (`classify_incident_report` se conserva
  como respaldo); el agente vive en `src/adapters/outbound/` y reutiliza
  `IncidentSemanticSearchPort` (ADR-006) para consultar el historial de incidentes similares; el
  fallback está garantizado por construcción porque el clasificador del dominio siempre está
  disponible; los tres canales comparten el mismo `IncidentService`, así que la degradación es
  idéntica en REST, CLI y MCP; replica el patrón ya probado de ADR-007; y la suite se mantiene
  100% offline con dobles de prueba.
- *Desventajas*: un puerto más y más lógica de composición en la factory; con el agente activo la
  clasificación deja de ser reproducible (la invariante §1.5 se sostiene solo en el camino por
  defecto y en el fallback); el prompt y el esquema de salida se vuelven código de producción; se
  asumen costo por token y latencia en cada triaje; y la salida del agente debe validarse contra
  los vocabularios cerrados para no eludir §1.4.

3. **Opción C — Ampliar las reglas literales con más patrones**:
- *Ventajas*: conserva el determinismo total y la reproducibilidad; sin dependencias nuevas ni
  enmienda constitucional; entrega inmediata y barata.
- *Desventajas*: no resuelve parafrasis: los patrones literales miden cadenas, no significado, y
  el caso INC-3102 demostró que el problema es estructural; cada falso positivo o negativo exige
  mantener reglas a mano y el diccionario crece sin cota; "hoy" e IDOR muestran que añadir
  patrones corrige síntomas, no la causa.
---
## 3. Decisión Arquitectónica
Se elige la **Opción B**: declarar `TriageClassifierPort` en `src/application/ports.py`, conservar
`RuleBasedTriageClassifier` (las reglas actuales) en `src/domain/` como *baseline* determinista e
implementar `LangGraphTriageAgent` en `src/adapters/outbound/`, reutilizando
`IncidentSemanticSearchPort` para recuperar incidentes similares que sirvan de referencia al
clasificar. El punto de composición cablea el agente solo cuando hay almacén vectorial y
credencial presente; en cualquier otro caso el clasificador del dominio es la ruta por defecto.
Ante cualquier excepción, timeout o falta de credencial, la clasificación degrada automáticamente
al clasificador determinista, de modo que el triaje nunca depende de la disponibilidad del
proveedor. La salida del agente se valida contra los vocabularios cerrados del dominio y falla
ruidosamente fuera de ellos, igual que la salida de las reglas.

El diagrama muestra solo capas y dirección de dependencias: las flechas sólidas son dependencias;
las discontinuas, satisfacción estructural del puerto sin importar la aplicación, que es como el
dominio implementa un `Protocol` sin depender de nadie.

```mermaid
flowchart LR
    subgraph IN["Adaptadores de entrada"]
        REST["REST"]
        CLI["CLI"]
        MCP["MCP"]
    end

    subgraph APP["Aplicación"]
        SVC["IncidentService"]
        TCP["TriageClassifierPort<br/>(typing.Protocol)"]
    end

    subgraph DOM["Dominio (determinista)"]
        RULES["RuleBasedTriageClassifier<br/>(classify_incident_report)"]
        VOCAB["Vocabularios cerrados y validación"]
    end

    subgraph OUT["Adaptadores de salida"]
        AGENT["LangGraphTriageAgent"]
        SEM["IncidentSemanticSearchPort<br/>(ADR-006)"]
        LLM["Proveedor de chat"]
    end

    REST --> SVC
    CLI --> SVC
    MCP --> SVC
    SVC --> TCP
    AGENT --> TCP
    RULES -.-> TCP
    AGENT --> SEM
    AGENT --> LLM
    AGENT --> VOCAB
    RULES --> VOCAB
```

Todos los canales consumen el mismo `IncidentService`, así que el respaldo determinista es
idéntico en REST, CLI y MCP sin lógica por canal.
---
## 4. Consecuencias y Trade-offs
- **Positivas**: el dominio queda intacto y sigue probándose sin I/O; el triaje conserva
  disponibilidad determinista sin conexión ni cuota del proveedor; el agente clasifica con
  referencia real (el historial de incidentes similares de ADR-006) en vez de solo patrones
  literales; la paridad de canales se preserva porque la estrategia vive tras un único puerto; la
  suite sigue 100% offline con dobles de prueba; y la arquitectura queda consistente con el patrón
  de degradación de ADR-007.
- **Negativas / Trade-offs**: con el agente activo la clasificación deja de ser reproducible, así
  que la invariante §1.5 se sostiene solo en el camino por defecto y en el fallback; se asumen
  costo por token y latencia en cada triaje agéntico; el prompt y el esquema de salida requieren
  mantenimiento cuando cambie el proveedor; hay un puerto más que mantener sincronizado con sus
  dos implementaciones; y este ADR pasa a ser el registro normativo de una excepción parcial a
  ADR-003 y a la constitución §1.2, que deben citarse al tocar el triaje.
