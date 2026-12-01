# ADR-005: Adaptador primario MCP con el SDK oficial v2 sobre stdio
- **Estado**: Aceptado
- **Fecha**: 2026-11-28
- **Autor(es)**: Equipo de Plataforma / Ingeniería IncidentOps
---
## 1. Contexto y Problema
El hito de la semana incorpora clientes LLM que deben operar IncidentOps sin conocer su
HTTP ni su CLI: necesitan descubrir capacidades (triaje, creación, resumen, SLA, ciclo de
vida y salud) y recibir descripciones que les permitan decidir cuándo invocar cada una. La
constitución (Principio II) ya reservó el hueco —"un futuro adaptador MCP se añade aquí
reutilizando el mismo servicio"— pero no fija ni el SDK, ni el transporte, ni cómo se
compone el adaptador.

La decisión es estructural porque introduce un tercer protocolo de entrada con su propio
ciclo de vida de proceso, su propia dependencia externa y una superficie de descubrimiento
(docstrings y anotaciones) que se convierte en contrato para un consumidor no determinista.
Cambiarla después obliga a reescribir el adaptador, el contrato de descubrimiento y las
pruebas de aceptación del hito.

Restricciones vigentes que acotan la elección: `src/adapters/inbound/` solo traduce,
valida y serializa; toda decisión de negocio vive en `IncidentService`; los adaptadores
primarios no construyen repositorios concretos (composición vía fábrica); `sqlite3`,
`psycopg`, `pgvector` y las librerías de agentes quedan prohibidos en esta capa; y el
Principio III exige declarar cada dependencia con versión mínima y justificarla en el
cambio que la introduce.
---
## 2. Opciones Consideradas
1. **Opción A — SDK oficial v2 (`mcp`) con `MCPServer` y transporte `stdio`**:
- *Ventajas*: el SDK mantiene el protocolo JSON-RPC, el descubrimiento de herramientas y la
  validación de esquemas; `stdio` no abre puertos ni exige autenticación (fuera de alcance
  constitucional) y el cliente LLM lanza el servidor como proceso hijo; las herramientas se
  registran con `@mcp.tool()` sobre funciones síncronas, que el SDK ejecuta en un hilo de
  trabajo; los errores anticipados se declaran con `ToolError` y llegan íntegros al modelo;
  el adaptador queda en ~300 líneas sin lógica de negocio.
- *Desventajas*: dependencia externa nueva (`mcp`) con su propio árbol transitivo; el
  transporte `stdio` reserva `stdout` al protocolo, así que cualquier `print` de diagnóstico
  rompe la sesión; el contrato de descubrimiento depende de los docstrings, que pasan a ser
  código de producción y deben mantenerse sincronizados con el servicio; el SDK fija la
  forma de los errores (`ToolError`) y de las anotaciones de herramienta.
2. **Opción B — SDK oficial v2 con transporte `streamable-http` como servicio de red**:
- *Ventajas*: un único proceso atiende a varios clientes y encaja con el runtime de
  contenedores ya existente; permite healthchecks HTTP y balanceo; no depende de que el
  cliente sepa lanzar un proceso hijo.
- *Desventajas*: expone una superficie de red que exige autenticación y autorización,
  explícitamente fuera de alcance en la constitución; añade puerto, TLS y configuración de
  despliegue que el hito no pide; multiplica los modos de fallo (red, sesiones, reconexión)
  sin aportar nada al caso de uso docente; y convierte una decisión de adaptador en una
  decisión de infraestructura que merecería su propio ADR.
3. **Opción C — No adoptar MCP: el cliente LLM consume la API REST o la CLI existentes**:
- *Ventajas*: cero dependencias nuevas y cero código nuevo; REST y CLI ya están probados y
  cubiertos por BDD; no hay contrato de descubrimiento que mantener.
- *Desventajas*: el cliente LLM tendría que conocer de antemano los endpoints y sus
  parámetros, sin descubrimiento ni descripciones por herramienta; la CLI no es invocable de
  forma fiable por un modelo (códigos de salida y `stdout` textual, no estructurado); y el
  hito pide explícitamente un tercer adaptador primario, por lo que la opción no lo satisface.
---
## 3. Decisión Arquitectónica
Se elige la **Opción A**: un adaptador primario MCP en `src/adapters/inbound/` construido
sobre el SDK oficial v2 (`mcp`, clase `MCPServer`) y ejecutado con `mcp.run()`, cuyo
transporte por defecto es `stdio`. El adaptador se compone con `create_incident_service()` de
`src/adapters/outbound/factory.py`; nunca importa repositorios concretos, drivers ni
librerías de agentes, y expone los mismos casos de uso que REST y CLI.

El contrato de descubrimiento es parte de la decisión: cada herramienta declara una
descripción multilínea (funcionamiento y efectos, argumentos, salida y errores) y anotaciones
de solo lectura o escritura, porque el cliente LLM decide con ese texto cuándo invocarla. Las
fallas anticipadas del caso de uso se traducen a `ToolError` con prefijos estables
(`invalid_argument`, `not_found`, `conflict`, `configuration`, `storage_unavailable`,
`internal_error`), de modo que el mensaje llega al modelo en lugar de degradarse a un error
genérico del SDK. Todo diagnóstico se emite por `sys.stderr`: `stdout` pertenece al protocolo.

La decisión no enmienda la constitución. El Principio II anticipa este adaptador y el
Principio III no declara exclusivo su catálogo de herramientas: MCP no sustituye a FastAPI
ni a Typer, añade un protocolo de entrada distinto. Sí obliga, en el mismo cambio, a declarar
`mcp` con versión mínima en `pyproject.toml` y a documentar el comando de arranque en
`AGENTS.md`.

El diagrama muestra la topología del proceso y la dirección única de las dependencias:

```mermaid
flowchart LR
    LLM["Cliente LLM<br/>(proceso padre)"] -- "JSON-RPC sobre stdio" --> MCP["Adaptador MCP<br/>inbound"]
    MCP --> SVC["IncidentService<br/>src/application"]
    SVC --> PORT["IncidentRepositoryPort"]
    FACTORY["factory.create_incident_service()"] -. "compone" .-> MCP
    FACTORY -. "compone" .-> OUT["Adaptadores outbound<br/>(SQLite, PostgreSQL)"]
    OUT --> PORT
```

Las flechas sólidas son dependencias de código; las punteadas, composición en el arranque.
El dominio no aparece porque el adaptador no lo conoce directamente: todo pasa por el caso
de uso compartido.
---
## 4. Consecuencias y Trade-offs
- **Positivas**: el proyecto obtiene un tercer adaptador primario que reutiliza
  `IncidentService` sin duplicar triaje, SLA ni validaciones (Principio I verificable: los
  escenarios MCP comparan su salida con la del servicio); el cliente LLM descubre las
  herramientas y sus límites sin leer el código; `stdio` evita abrir superficie de red y
  mantener autenticación; la frontera se puede verificar estáticamente, porque Ruff prohíbe
  en esta capa los drivers, `pgvector` y las librerías de agentes, y la prueba `ast` exige
  que todo import de `src.adapters.outbound` sea la fábrica.
- **Negativas / Trade-offs**: `mcp` es una dependencia externa nueva con árbol transitivo
  propio que hay que actualizar y auditar; el proceso `stdio` no comparte estado entre
  sesiones si se usa el `DATABASE_URL` por defecto (`sqlite:///:memory:`), de modo que el
  despliegue real debe configurar un archivo SQLite o PostgreSQL; los docstrings de las
  herramientas pasan a ser contrato público y su desactualización degrada la elección de
  herramientas por parte del modelo; el SDK impone su forma de error (`ToolError`) y sus
  anotaciones, lo que limita el control sobre el formato exacto que ve el cliente; el
  transporte `streamable-http` queda fuera de esta decisión y exigiría un ADR propio si el
  hito lo requiere.
