# Roadmap de IncidentOps

Borrador. Hitos ordenados de forma tentativa; cada uno entrega valor operativo por sí solo.

| Hito | Resultado esperado |
| :--- | :--- |
| **H001** | Triaje multi-interfaz |
| **H002** | Resumen de incidentes activos |
| **H003** | Ciclo de vida, duplicados y SLA |
| **H004** | Persistencia relacional dedicada y runtime en contenedores |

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

## Fuera de alcance por ahora

Rutas HTTP, librerías, contratos de API, autenticación, multi-tenancy y proveedor de nube. Se
definirán al iniciar cada hito.
