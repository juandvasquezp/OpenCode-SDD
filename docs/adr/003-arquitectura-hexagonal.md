# ADR-003: Adopción de Arquitectura Hexagonal (Puertos y Adaptadores)
- **Estado**: Propuesto
- **Fecha**: 2026-11-23
- **Autor(es)**: Equipo de Ingeniería IncidentOps
---
## 1. Contexto y Problema
IncidentOps nació como un conjunto plano de módulos en `src/`: las reglas de triaje conviven con
la lectura de JSON y la impresión por terminal (`triage_rules.py`), el cálculo de SLA convive con
un harness de verificación (`sla_calculator.py`) y el repositorio SQLite importa directamente la
tabla de políticas y el evaluador de SLA (`incident_repository.py`). No existe una frontera
explícita entre reglas de negocio, casos de uso, persistencia y transporte.

El roadmap exige que el mismo comportamiento determinista se consuma desde web y terminal
(H001, H002), que el ciclo de vida y los duplicados se persistan (H003) y que la persistencia
relacional sea dedicada e intercambiable en un runtime reproducible (H004). Si esas interfaces y
motores se añaden sobre la estructura actual, cada uno tenderá a duplicar orquestación y a
arrastrar detalles de framework o de SQLite hacia las reglas.

La decisión es estructural y difícil de revertir: fija la dirección de dependencias y las
fronteras de todo el código futuro. Restricciones vigentes: determinismo con biblioteca estándar,
sin ML ni librerías de calendario; Python ≥ 3.10; `tiktoken` solo para la auditoría de contexto;
comportamiento funcional actual equivalente; sin contratos HTTP ni de persistencia definidos aún.
---
## 2. Opciones Consideradas
1. **Opción A — Capas tradicionales acopladas a FastAPI/SQLite**:
- *Ventajas*: menor indirección inicial; entrega rápida de los primeros endpoints; estructura
  familiar para cualquier equipo; menos piezas que mantener mientras el producto es pequeño.
- *Desventajas*: los tipos de FastAPI y de `sqlite3` tienden a filtrarse hacia los servicios y
  las reglas; probar la lógica exige montar la aplicación o una base de datos; la CLI y un futuro
  MCP duplican la orquestación o acceden por atajos; cambiar de motor relacional obliga a tocar
  el núcleo; el framework termina dictando las fronteras del dominio.
2. **Opción B — Arquitectura hexagonal (puertos y adaptadores)**:
- *Ventajas*: el dominio (`src/domain/`) queda puro y probado sin I/O; `src/application/`
  orquesta casos de uso mediante `IncidentService` y define puertos con `typing.Protocol`;
  `src/adapters/inbound/` (REST, CLI, futuro MCP) y `src/adapters/outbound/` (SQLite, futuro
  PostgreSQL) son sustituibles; la misma lógica sirve a todas las interfaces; el motor de base de
  datos se intercambia sin tocar dominio ni casos de uso; las decisiones de framework se posponen.
- *Desventajas*: más módulos, indirección y mapeos entre dominio, persistencia y transporte;
  mayor costo inicial y disciplina constante para no filtrar dependencias hacia dentro; riesgo de
  sobrediseño si los puertos crecen sin necesidad; migración no trivial desde el `src/` plano.
---
## 3. Decisión Arquitectónica
Se elige la **Opción B**: adoptar Arquitectura Hexagonal con dependencias dirigidas hacia el
dominio. `src/domain/` concentra entidades, valores y reglas deterministas (triaje, severidad,
SLA) sin importar frameworks, SQLite ni transporte. `src/application/` expone los casos de uso a
través de `IncidentService` y declara los puertos que necesita con `typing.Protocol`, de modo que
sigue siendo biblioteca estándar y no incorpora un framework de inyección de dependencias.
`src/adapters/inbound/` traduce REST, CLI y el futuro MCP a llamadas al servicio;
`src/adapters/outbound/` implementa los puertos con SQLite hoy y con otro motor relacional cuando
H004 lo requiera.

La razón es que el roadmap no pide una interfaz ni una base de datos, sino varias interfaces y una
persistencia reemplazable sobre el mismo comportamiento. La arquitectura hexagonal convierte esa
variabilidad en adaptadores y protege el núcleo determinista, que es el activo difícil de
reemplazar. El diagrama muestra solo fronteras y dirección de dependencias:

```mermaid
flowchart LR
    subgraph IN["Adaptadores de entrada"]
        REST["REST"]
        CLI["CLI"]
        MCP["MCP (futuro)"]
    end

    subgraph APP["Aplicación"]
        SVC["IncidentService"]
        PORTS["Puertos (typing.Protocol)"]
    end

    subgraph DOM["Dominio"]
        CORE["Entidades, triaje y SLA"]
    end

    subgraph OUT["Adaptadores de salida"]
        SQLITE["SQLite"]
        POSTGRES["PostgreSQL (futuro)"]
    end

    REST --> SVC
    CLI --> SVC
    MCP --> SVC
    SVC --> CORE
    SVC --> PORTS
    SQLITE --> PORTS
    POSTGRES --> PORTS
```

Todas las flechas representan dependencias: los adaptadores dependen de la aplicación, la
aplicación del dominio, y el dominio no depende de nadie.
---
## 4. Consecuencias y Trade-offs
- **Positivas**: el núcleo determinista se prueba y evoluciona sin base de datos, HTTP ni CLI; las
  interfaces web, terminal y MCP comparten exactamente los mismos casos de uso; el motor
  relacional es reemplazable sin reescribir reglas; las decisiones de framework quedan aisladas;
  la migración puede hacerse de forma incremental manteniendo el comportamiento observable.
- **Negativas / Trade-offs**: más estructura, mapeos y archivos que en un `src/` plano; mayor
  esfuerzo inicial y riesgo de sobrediseño si se crean puertos para necesidades hipotéticas; exige
  disciplina de revisión para impedir que `sqlite3`, FastAPI o tipos de transporte entren al
  dominio; el equipo debe conocer el patrón y mantener los adaptadores sincronizados con sus
  puertos.
