# ADR-004: Persistencia dual SQLite/PostgreSQL sin ORM y runtime multi-contenedor
- **Estado**: Propuesto
- **Fecha**: 2026-11-24
- **Autor(es)**: Equipo de Plataforma / Ingeniería IncidentOps
- **Reemplaza a**: `ADR-001` (parcialmente: la restricción de "solo `sqlite3` sin dependencias
  externas"; ver Decisión)
---
## 1. Contexto y Problema
El hito H004 exige una base relacional **dedicada**, un chequeo de conectividad real contra el
motor activo y un runtime reproducible de dos contenedores (API y base de datos). Hoy el único
adaptador de persistencia es `SQLiteIncidentRepository`: la fábrica
(`src/adapters/outbound/factory.py`) rechaza cualquier esquema de `DATABASE_URL` distinto de
`sqlite://`, y el puerto `IncidentRepositoryPort.check_health` solo puede verificar un almacén
embebido en proceso.

La constitución (Principio III) fija la persistencia en `sqlite3` de la biblioteca estándar
"hasta emitir un ADR específico para otro motor", y ADR-001 restringe el acceso a datos a
`sqlite3` con SQL parametrizado, sin ORMs ni capas de abstracción pesadas. El Principio II
(arquitectura hexagonal de ADR-003) ya reservó el hueco: los adaptadores de salida son
intercambiables y la incorporación de un motor nuevo exige su propio ADR previo. Este documento
es ese ADR.

La decisión es estructural y difícil de revertir por dos razones entrelazadas: el conjunto de
motores permitidos (y su driver) define el contrato de los adaptadores de salida, y elegir un
motor cliente-servidor como PostgreSQL fuerza la topología de runtime: a diferencia de SQLite,
no vive en el proceso de la API sino en un contenedor dedicado con ciclo de vida propio. Motor y
topología forman por tanto una sola decisión de infraestructura.
---
## 2. Opciones Consideradas
1. **Opción A — Persistencia dual SQLite/PostgreSQL sin ORM, seleccionada por `DATABASE_URL`**:
- *Ventajas*: SQLite sigue siendo el motor de desarrollo local y de la suite de pruebas (rápido,
  en memoria, sin servicios externos); PostgreSQL cubre el despliegue real con un motor
  cliente-servidor dedicado; la selección por configuración ya existe como patrón (fábrica) y no
  añade un mecanismo nuevo; sin ORM, el SQL parametrizado mantiene el dominio y la aplicación
  ajenos al motor.
- *Desventajas*: dos adaptadores de salida que mantener en paridad (mismo esquema, mismas
  consultas semánticamente equivalentes con marcadores distintos: `?` frente a `%s`); el driver
  `psycopg` es una dependencia nueva que exige enmendar el Principio III; los tipos nativos de
  cada motor obligan a fijar una convención de serialización común.
2. **Opción B — Migración completa a PostgreSQL con ORM (p. ej. SQLAlchemy)**:
- *Ventajas*: un solo motor y un solo adaptador elimina la paridad doble; el ORM aporta
  migraciones versionadas, tipos nativos (p. ej. `TIMESTAMPTZ`), relación objeto-tabla y menos SQL
  manual; el ecosistema (Alembic, herramientas de inspección) acelera la evolución del esquema.
- *Desventajas*: la constitución veta los ORMs (Principio III y ADR-001) y enmendarla para
  permitirlos es un cambio de calado mucho mayor que añadir un driver; el ORM tiende a filtrar
  sus tipos y sesiones hacia la aplicación, acoplando los casos de uso al framework y erosionando
  el Principio II; rompe la paridad con las pruebas locales rápidas, que hoy corren sobre SQLite
  en memoria sin servicios externos; un único motor elimina el modo embebido de desarrollo.
3. **Opción C — Conservar SQLite embebido en el contenedor de la API con volumen montado**:
- *Ventajas*: cambio mínimo (el adaptador actual sirve casi tal cual); sin dependencias nuevas ni
  enmienda constitucional; un solo contenedor simplifica el despliegue; el archivo en volumen es
  trivial de inspeccionar.
- *Desventajas*: no satisface el hito: H004 exige una base relacional dedicada, chequeo de
  conectividad real contra un servicio externo y una topología de dos contenedores; SQLite
  embebido compite por I/O con el proceso de la API en el mismo contenedor; el chequeo de salud
  degeneraría en un `SELECT 1` en proceso, que no verifica la conectividad de red que el hito
  pide demostrar.
---
## 3. Decisión Arquitectónica
Se elige la **Opción A**: persistencia dual SQLite/PostgreSQL **sin ORM**, con driver
`psycopg[binary]` y SQL parametrizado (`%s` como marcador y `dict_row` para filas como
diccionarios), seleccionando el adaptador activo mediante `DATABASE_URL` (default
`sqlite:///:memory:`) en la fábrica de `src/adapters/outbound/`. Los **timestamps se almacenan
en ISO 8601 en columnas `TEXT`** en ambos motores: mismo formato serializado, mismas
comparaciones lexicográficas y cero conversión de zonas horarias delegada al motor. La paridad
temporal es exacta entre SQLite y PostgreSQL porque ninguno interpreta el valor: el dominio
(`normalize_timestamps`) sigue siendo el único dueño de la convención naive/aware.

La topología de runtime es la orquestación multi-contenedor con Docker Compose: un servicio `api`
y un servicio `db` sobre la imagen `postgres:16-alpine` con volumen persistente y healthcheck
`pg_isready`; el `DATABASE_URL` del servicio `api` apunta al servicio `db`; `api` declara
`depends_on` con condición `service_healthy` y expone su propio healthcheck sobre `/health`.

**Reemplazo parcial de ADR-001**: queda vigente la prohibición de ORMs y capas de abstracción
pesadas, y SQLite sigue siendo el motor de desarrollo local y de pruebas. Lo que cambia es el
conjunto de motores permitidos: se añade PostgreSQL vía `psycopg` sin ORM. Las consultas
parametrizadas de ADR-001 se conservan; solo cambia el marcador según el driver.

Esta decisión **exige enmendar el Principio III de la constitución** en el mismo cambio que la
implemente (la cláusula "hasta emitir un ADR específico para otro motor" se consume aquí). El
Principio II queda intacto: `src/adapters/outbound/` sigue siendo la única capa que toca drivers
de base de datos, oculta tras `IncidentRepositoryPort`; dominio y aplicación no conocen
`psycopg` ni `sqlite3`.

El diagrama muestra la topología de contenedores y la dirección de las dependencias entre capas:

```mermaid
flowchart LR
    subgraph COMPOSE["Docker Compose — runtime multi-contenedor"]
        subgraph API_SVC["servicio api"]
            IN["Adaptadores inbound<br/>(REST, CLI)"]
            SVC["IncidentService"]
            PORT["IncidentRepositoryPort"]
            OUT["Adaptadores outbound<br/>(SQLite, PostgreSQL)"]
        end
        subgraph DB_SVC["servicio db"]
            PG[("PostgreSQL 16<br/>(volumen persistente)")]
        end
    end

    SQLITE[("SQLite<br/>(desarrollo local y pruebas)")]

    IN --> SVC
    SVC --> PORT
    OUT --> PORT
    OUT --> PG
    OUT --> SQLITE
    API_SVC -. "depends_on:<br/>service_healthy" .-> DB_SVC
```

Todas las flechas sólidas son dependencias de código: los adaptadores implementan el puerto, la
aplicación solo conoce el puerto, y el dominio no aparece porque no depende de la persistencia.
---
## 4. Consecuencias y Trade-offs
- **Positivas**: el hito H004 obtiene una base relacional dedicada con conectividad real
  verificable (`check_health` contra un servicio externo) y un runtime reproducible de dos
  contenedores; el desarrollo local y la suite de pruebas conservan la velocidad de SQLite en
  memoria; la paridad ISO 8601 en `TEXT` elimina toda conversión de zonas horarias del motor y
  hace los valores comparables byte a byte entre motores; sin ORM, el SQL parametrizado mantiene
  el dominio y la aplicación ajenos al motor (Principio II verificable con Ruff y la prueba de
  arquitectura); la selección por `DATABASE_URL` no introduce un mecanismo nuevo de configuración.
- **Negativas / Trade-offs**: dos adaptadores de salida en paridad permanente (esquema, consultas
  y semántica de errores) con marcadores distintos (`?` frente a `%s`); `psycopg[binary]` es una
  dependencia nueva que debe declararse en `pyproject.toml` y justificarse, y consume la
  cláusula de enmienda del Principio III: la constitución debe actualizarse en el mismo cambio o
  el ADR no puede aplicarse; almacenar timestamps en `TEXT` renuncia a los tipos temporales
  nativos de PostgreSQL (validación de rango y aritmética del motor) a cambio de la paridad
  exacta; el runtime multi-contenedor añade orquestación, healthchecks y un volumen persistente
  que operar; las pruebas contra PostgreSQL exigen un servicio levantado, por lo que la suite
  rápida sigue corriendo sobre SQLite y la cobertura del adaptador PostgreSQL debe ser explícita.
