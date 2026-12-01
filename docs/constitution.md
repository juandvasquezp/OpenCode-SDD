# Constitución de IncidentOps

- **Estado**: Aceptado (enmendado por ADR-008)
- **Fecha**: 2026-12-01
- **Ámbito**: todo el repositorio (`src/`, `tests/`, `docs/`, configuración)
- **Carácter**: normativo; solo cambia por enmienda deliberada (§5)

Fija los principios no negociables del proyecto. `docs/ROADMAP.md` define el qué y en qué orden;
los ADR registran las decisiones estructurales que los materializan; `AGENTS.md` contiene la guía
operativa (comandos, rutas, trampas). Ante conflicto, prevalece esta constitución: un ADR, una
práctica o una convención que la contradiga exige enmendarla primero.

## 1. Dominio determinista único

### 1.1 Una sola fuente de verdad
- Triaje, severidad, SLA, equipos, estados y agrupación de duplicados se definen **una vez** en el
  dominio (`src/domain/`). Ninguna capa externa los reimplementa, los replica en tablas propias ni
  los recalcula "por conveniencia".
- Los adaptadores solo traducen, validan y serializan en la frontera; toda decisión de negocio se
  delega en el dominio o en el caso de uso compartido.
- Determinismo obligatorio: solo biblioteca estándar (`datetime`, `sqlite3`). Sin ML, sin
  librerías de calendario y sin fuentes de tiempo implícitas: toda evaluación recibe su
  `reference_time` explícita.
- `tiktoken` queda confinado a la auditoría de contexto.

### 1.2 Triaje
- El motor de triaje determinista por reglas (`classify_incident_report`) es el *baseline* y el
  mecanismo de respaldo obligatorio: reglas ordenadas donde gana la primera que coincide, con
  reglas primarias y un conjunto de respaldo (*fallback*) para reportes ambiguos.
- La clasificación puede provenir de un clasificador con IA que resida en `src/adapters/outbound/`
  e implemente `TriageClassifierPort` (ADR-008), con respaldo determinista garantizado: ante
  cualquier fallo, sin conexión o sin cuota del proveedor, la clasificación degrada
  automáticamente al motor de reglas en todos los canales.
- El dominio (`src/domain/`) permanece 100% puro y determinista: conserva
  `classify_incident_report` como respaldo y no incorpora SDKs de LLM, LangGraph ni MCP.
- Toda clasificación produce: severidad, componente, equipo recomendado, `duplicate_group_key` y
  `rationale` en español, siempre dentro de los vocabularios cerrados de §1.4; una salida del
  clasificador con IA fuera del vocabulario falla ruidosamente, igual que la de las reglas.
- El equipo se deriva del componente por un mapa por defecto; una regla puede sobrescribirlo
  (`team_override`). Nunca se emiten equipos fuera del vocabulario cerrado.
- Un reporte sin regla aplicable es un error explícito, no una clasificación silenciosa.
- El clasificador con IA se prueba con pruebas automatizadas 100% offline mediante dobles de
  prueba; la suite no requiere red ni credenciales.

### 1.3 SLA y escalamiento
Tabla normativa (ADR-002), única y vigente:

| Severidad | Resolución máxima | Cobertura            |
| :-------- | ----------------: | :------------------- |
| `P0`      |           60 min | 24x7                 |
| `P1`      |          240 min | 24x7                 |
| `P2`      |          480 min | L-V 08:00–18:00      |
| `P3`      |         1440 min | L-V 08:00–18:00      |

- Horario hábil: lunes a viernes, 08:00–18:00 (600 min/día), sin feriados; sábados y domingos no
  consumen SLA. `tzinfo` se hereda de las marcas evaluadas.
- `elapsed_minutes`: diferencia continua en `O(1)` para P0/P1; acumulación día a día por
  intersección con la ventana hábil en `O(D)` para P2/P3.
- `is_breached` es verdadero solo si `elapsed_minutes > max_resolution_minutes` (estrictamente).
- Escalamiento preventivo al 75 %: `escalation_threshold_ratio = 0.75` y
  `escalation_limit = int(max_resolution_minutes * 0.75)`. Un incidente no `RESOLVED` requiere
  escalamiento al alcanzar el umbral **o** al incumplir; al pasar a `RESOLVED` deja de requerirlo.
- El escalamiento se expone como bandera calculada (`requires_escalation`); persistir el estado
  `ESCALATION_REQUIRED` es una decisión del caso de uso, no una consecuencia implícita del cálculo.

### 1.4 Vocabularios cerrados
- Severidades: `P0`, `P1`, `P2`, `P3`.
- Estados: `OPEN`, `IN_PROGRESS`, `ESCALATION_REQUIRED`, `RESOLVED` (mayúsculas, sin variantes).
- Equipos: `Backend-Core`, `Platform-SRE`, `Data-DBA`, `Security-IAM`.
- `duplicate_group_key`: vocabulario cerrado con formato `componente:síntoma`.
- Añadir un equipo o una clave exige actualizar el vocabulario **y** las reglas en el mismo cambio.
  Los resultados de triaje se validan al construirse y fallan ruidosamente fuera del vocabulario.

### 1.5 Invariantes verificables
- `data/sample_incidents.json` sigue siendo el fixture canónico de 10 casos.
- Los mismos casos producen idénticas salidas (severidad, componente, equipo, clave y minutos) sin
  importar qué adaptador primario los invoque.

## 2. Arquitectura hexagonal (ADR-003)

ADR-003 sigue en estado **Propuesto** como registro de diseño, pero esta constitución lo hace
vinculante desde su aprobación: el destino hexagonal y la dirección de dependencias ya no son
opcionales, aunque la migración aún no esté completa.

### 2.1 Dirección de dependencias
- `src/domain/` no importa frameworks, `sqlite3`, `typer`, `fastapi` ni `src.adapters`.
- `src/application/` depende solo del dominio y de la biblioteca estándar.
- `src/adapters/**` depende de `src/application/` (y del dominio para sus tipos), nunca al revés.
- Una prueba de arquitectura basada en `ast` verifica esta dirección y hace fallar la suite si se
  viola.

### 2.2 Estructura
- `src/domain/`: entidades, objetos de valor y reglas puras (triaje, severidad, SLA, estados,
  `duplicate_group_key`).
- `src/application/`: casos de uso compartidos (`IncidentService`) y puertos declarados con
  `typing.Protocol`; sin framework de inyección de dependencias.
- `src/adapters/inbound/`: adaptadores primarios REST (FastAPI) y CLI (Typer). Un futuro adaptador
  MCP se añade aquí reutilizando el mismo servicio, sin reimplementar triaje ni SLA.
- `src/adapters/outbound/`: adaptadores secundarios intercambiables (`sqlite3` hoy, otro motor
  después) que implementan los puertos de la aplicación.

### 2.3 Reglas de frontera
- Los esquemas de transporte (Pydantic, modelos de CLI) viven en el adaptador y se mapean a
  entidades de dominio; nunca cruzan hacia dentro.
- Toda interfaz (REST, CLI, futuro MCP) expone el mismo comportamiento observable; solo cambian
  serialización, códigos de salida y formato de error.
- La migración desde el `src/` plano actual es incremental y sin cambio de comportamiento. Ese
  código es heredado: no se le añaden capacidades nuevas y ningún módulo nuevo copia su lógica.
- La deuda intencional de `get_active_incidents_summary` se conserva hasta que una tarea pida
  explícitamente optimizarla.

## 3. Gobernanza técnica y calidad

### 3.1 Plataforma
- Python ≥ 3.10 gestionado con `uv`; `uv sync` es el único mecanismo de preparación del entorno.
- Dependencias declaradas en `pyproject.toml` con versión mínima; cada dependencia nueva se
  justifica en el cambio que la introduce.
- REST: FastAPI + Pydantic v2. CLI: Typer. No se adoptan frameworks alternativos para las mismas
  funciones.

### 3.2 Persistencia
- `sqlite3` de la biblioteca estándar, sin ORMs ni capas de abstracción pesadas.
- El acceso a datos vive en `src/adapters/outbound/` y se oculta tras un puerto.
- Cambiar el motor de base de datos (p. ej. PostgreSQL en H004) exige su propio ADR previo; no se
  hace por configuración ni por conveniencia.

### 3.3 Especificación y pruebas
- Cada capacidad se especifica en BDD con escenarios `Given / When / Then` antes de implementarse,
  en español y con lenguaje de negocio.
- Las pruebas de aceptación automatizadas usan `pytest` y recorren esos escenarios por cada
  adaptador primario.
- El dominio se prueba sin I/O; los adaptadores secundarios, con `:memory:` o dobles de prueba.
- `uv run pytest` debe estar en verde para dar un cambio por terminado; los smoke tests `-m`
  actuales se conservan como verificación rápida.

### 3.4 Definition of Done
Un cambio está terminado cuando los escenarios BDD afectados pasan, `uv run pytest` está en verde,
la prueba de arquitectura sigue en verde, ADR y constitución siguen siendo ciertos, y
`CONTEXT_LOG.md` se actualiza si cambiaron `src/`, `data/` o `docs/adr/`.

## 4. Fuera de alcance
Contratos HTTP concretos, autenticación, multi-tenancy, proveedor de nube, linter/type checker
obligatorios y CI. Se definen al iniciar el hito correspondiente y no pueden contradecir §1–§3.

## 5. Enmiendas
- Cambiar §1 exige un ADR aceptado (afecta comportamiento observable).
- Cambiar §2 exige un ADR que reemplace a ADR-003.
- Cambiar §3 exige actualizar `pyproject.toml` y `AGENTS.md` en el mismo cambio.
- Toda enmienda actualiza estado y fecha del encabezado.
