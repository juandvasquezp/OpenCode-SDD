# Roadmap de IncidentOps

Borrador. Hitos ordenados de forma tentativa; cada uno entrega valor operativo por sí solo.

| Hito | Resultado esperado |
| :--- | :--- |
| **H001** | Triaje multi-interfaz |
| **H002** | Resumen de incidentes activos |
| **H003** | Ciclo de vida, duplicados y SLA |
| **H004** | Persistencia relacional dedicada y runtime en contenedores |
| **H005** | Adaptador MCP para clientes LLM |
| **H006** | Duplicados semánticos y búsqueda por similitud |
| **H007** | Triaje agéntico con respaldo determinista |
| **H008** | Evaluación sistemática de agentes (*graders & evals*) |
| **H009** | Endurecimiento de seguridad en adaptadores y quality gates |

## H001 — Triaje multi-interfaz

Exponer la clasificación y el enrutamiento determinista de reportes, sin persistencia, para
consumo inmediato desde web y terminal.

- Cada reporte se evalúa de forma aislada; no se conserva historial.
- La misma clasificación y el mismo enrutamiento aplican en ambas interfaces.
- **Listo cuando** un reporte enviado desde web o terminal devuelve de inmediato su resultado de
  triaje.

## H002 — Resumen de incidentes activos

Permitir consultar los incidentes actualmente activos, los incumplimientos de SLA y el filtrado
por componente desde web y terminal.

- Visión de solo lectura, orientada a operación.
- Mismo resumen disponible en ambas interfaces.
- **Listo cuando** es posible identificar qué está activo, qué incumplió su SLA y acotar la
  consulta a un componente.

## H003 — Ciclo de vida, duplicados y SLA

Registrar incidentes entrantes de forma persistente, alertar si ya existe otro equivalente abierto
y auditar su SLA en cualquier instante de referencia.

- El ciclo de vida del incidente queda registrado y consultable.
- En el momento del registro se advierte si hay un incidente equivalente abierto.
- La auditoría de SLA es reproducible para una marca de tiempo dada.
- **Listo cuando** un incidente puede registrarse, seguir su ciclo de vida, detectar duplicados
  abiertos y auditar su SLA en el pasado o en el presente.

## H004 — Persistencia relacional dedicada y runtime en contenedores

Preparar el servicio para ejecución reproducible en contenedores, con base de datos relacional
dedicada y un chequeo real de conectividad operativa.

- La base de datos relacional forma parte del servicio, no un almacenamiento implícito compartido.
- El chequeo de conectividad refleja el estado operativo real, no solo que el proceso arrancó.
- **Listo cuando** el servicio se ejecuta de forma reproducible en un contenedor contra su base
  dedicada y el chequeo confirma conectividad operativa.

## H005 — Adaptador MCP para clientes LLM

Exponer los casos de uso de IncidentOps como herramientas MCP que un cliente LLM pueda descubrir
y ejecutar, sin duplicar reglas de negocio ni abrir superficie de red.

- El adaptador reutiliza el mismo servicio compartido que web y terminal.
- El cliente descubre las herramientas y sus límites por descripciones completas.
- **Listo cuando** un cliente MCP lista las siete herramientas y ejecuta triaje, registro, resumen,
  auditoría de SLA, ciclo de vida, búsqueda por similitud y chequeo de salud sobre el mismo
  servicio.

## H006 — Duplicados semánticos y búsqueda por similitud

Reconocer que dos reportes describen el mismo incidente aunque estén redactados distinto, sin
perder el comportamiento determinista actual ni romper el registro cuando falle el proveedor.

- La recuperación por similitud vive en el almacén vectorial; la decisión final se verifica y se
  justifica.
- Sin candidatos no se invoca al modelo; ante cualquier fallo se degrada al detector determinista.
- **Listo cuando** registrar un incidente equivalente redactado distinto reporta el duplicado, la
  búsqueda por similitud responde por MCP y la suite sigue sin red ni credenciales.

## H007 — Triaje agéntico con respaldo determinista

Sustituir las reglas literales de clasificación de severidad, componente, equipo recomendado y
clave de correlación por un agente inteligente que utilice el historial de incidentes similares
como referencia, preservando el motor determinista como respaldo automático en todos los canales.

- El agente consulta los incidentes parecidos ya registrados antes de clasificar y emite su
  resultado dentro de los vocabularios cerrados vigentes.
- Ante cualquier fallo, sin conexión o sin cuota del proveedor, la clasificación degrada al motor
  determinista sin intervención y sin cambio observable en REST, CLI ni MCP.
- **Listo cuando** un reporte parafraseado se clasifica usando el historial de incidentes
  similares, y el mismo reporte, con el agente caído o sin credenciales, se clasifica de forma
  determinista por cualquiera de los tres canales.

## H008 — Evaluación sistemática de agentes (*graders & evals*)

Disponer de una suite de evaluación reproducible que compare cuantitativamente los clasificadores
deterministas heredados frente a los agentes LangGraph, en métricas exactas y en calidad de
justificación (LLM-as-a-Judge), sobre una plataforma de evaluación autohospedada en contenedores.

- La suite vive fuera del núcleo hexagonal (`evals/`) y ejecuta contra contenedores dedicados del
  perfil `eval`, sin alterar la base de datos operativa.
- Cada evaluación combina scorers deterministas sobre contratos estructurados con un juez LLM
  parametrizado, y se audita periódicamente contra veredictos humanos.
- **Listo cuando** las corridas comparativas del baseline y del agente son reproducibles desde
  terminal, comparables en la UI de la plataforma, y la confiabilidad del juez queda medida contra
  juicio humano.

## H009 — Endurecimiento de seguridad en adaptadores y quality gates

Cerrar los vectores restantes del threat model de la Semana 5 con defensas que viven en los
adaptadores, sin comprometer la pureza del dominio: V1 (inyección de prompt directa e
*Indirect RAG Poisoning* sobre el agente de triaje) y V4 (frontera HTTP, contenedor y análisis
estático).

- El agente de triaje sanea y delimita todo contenido externo (reporte entrante e incidentes
  históricos recuperados) y un veto determinista protege el invariante crítico: ninguna
  directiva inyectada puede degradar un incidente P0 hacia P2/P3 ni desviarlo de su equipo.
- La frontera HTTP admite autenticación opcional por clave de API, rechaza payloads
  sobredimensionados en el transporte y nunca filtra detalles internos en sus errores; el
  contenedor de runtime ejecuta como usuario sin privilegios.
- El pipeline de integración continua exige cobertura del núcleo y análisis estático de
  seguridad en cada cambio, como compuertas bloqueantes.
- **Listo cuando** las corridas adversariales Antes/Después (RED/GREEN) muestran los invariantes
  de seguridad preservados sin alterar los controles benignos, la suite offline sigue en verde
  sin red ni credenciales y las compuertas de calidad bloquean la integración cuando fallan.

## Fuera de alcance por ahora

Rutas HTTP, librerías, contratos de API concretos, multi-tenancy y proveedor de nube. Se
definen al iniciar cada hito; la autenticación opcional de la frontera HTTP y las compuertas de
calidad y seguridad de CI quedaron definidas por H009.
