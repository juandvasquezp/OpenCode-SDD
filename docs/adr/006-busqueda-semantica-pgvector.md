# ADR-006: Búsqueda semántica de duplicados con pgvector sobre el PostgreSQL existente
- **Estado**: Aceptado
- **Fecha**: 2026-12-01
- **Autor(es)**: Equipo de Plataforma / Ingeniería IncidentOps
---
## 1. Contexto y Problema
La detección de duplicados vigente compara la clave determinista `duplicate_group_key`
(`componente:síntoma`) que produce el triaje. Esa igualdad exacta es barata y explicable, pero no
reconoce dos reportes que describen el mismo incidente con otra redacción y acierta solo si el
triaje los clasificó con la misma clave. El sistema necesita, además, recuperar incidentes
*parecidos* por significado manteniendo el control humano sobre la decisión final.

La decisión es estructural porque introduce dos dependencias nuevas en el borde de salida —un
motor vectorial y un proveedor de embeddings externo—, cambia el requisito operativo del motor de
base de datos (la extensión `vector` debe estar disponible) y añade un costo recurrente: cada
texto indexado se convierte en un vector calculado por un servicio de terceros. Revertirla obliga a
migrar los datos indexados y a retirar la extensión.

Restricciones vigentes que acotan la elección: el dominio no conoce vectores ni librerías de ML
(ADR-003); el acceso a datos vive exclusivamente en `src/adapters/outbound/` tras un puerto; la
suite debe pasar sin red, sin PostgreSQL y sin credenciales; y la persistencia relacional ya es
PostgreSQL en contenedor (ADR-004).
---
## 2. Opciones Consideradas
1. **Opción A — Extensión `pgvector` y embeddings de Gemini en el PostgreSQL existente**:
- *Ventajas*: el índice vectorial vive junto a los incidentes, en el motor que ya opera el
  servicio; `pgvector` ofrece distancia coseno e índice HNSW con SQL declarativo, así que el
  adaptador no añade infraestructura ni un protocolo nuevo; la búsqueda se expresa como una
  consulta más y comparte transacción, respaldo y volumen con el resto de los datos; una
  dimensión fija (768) permite declarar el tipo de columna y validar el vector al escribir.
- *Desventajas*: el motor debe evolucionar de la imagen oficial de PostgreSQL a una que incluya
  la extensión; el adaptador asume un proveedor de embeddings externo con credencial, latencia y
  cuota propias; la calidad de la recuperación queda atada al modelo de embeddings vigente; y
  actualizar la dimensión del modelo exige recrear tabla e índice.

2. **Opción B — Vectores serializados en SQLite con similitud coseno en Python**:
- *Ventajas*: cero dependencias nuevas, cero credenciales y la suite sigue siendo puramente local;
  mantiene el motor por defecto y su modo `:memory:` sin cambios.
- *Desventajas*: la similitud se calcula en el proceso sobre todas las filas, con costo lineal y
  sin índice; empeora con el volumen y bloquea el adaptador durante la consulta; duplica en Python
  una operación que el motor relacional ya resuelve mejor; y obliga a implementar y probar
  distancias y normalización propias, superficie propensa a errores numéricos.

3. **Opción C — Mantener solo la clave determinista y no incorporar similitud semántica**:
- *Ventajas*: sin dependencias ni costos nuevos; la decisión de duplicado sigue siendo trivial de
  explicar y de auditar; no hay nada que indexar ni que reindexar.
- *Desventajas*: no cubre el caso de reportes equivalentes con redacción distinta, que es
  justamente el problema que motiva la capacidad; deja el sistema dependiente de que el triaje
  acierte la clave; y desaprovecha el texto crudo, que ya se persiste íntegro.
---
## 3. Decisión Arquitectónica
Se elige la **Opción A**: un adaptador secundario que implementa el puerto de búsqueda semántica
sobre PostgreSQL con la extensión `pgvector`, indexando cada incidente como un vector de 768
dimensiones calculado por un proveedor de embeddings inyectable (Gemini por defecto) y recuperando
coincidencias con similitud coseno ordenada por un índice HNSW.

```mermaid
flowchart LR
    SVC["IncidentService<br/>(aplicación)"] --> SP["IncidentSemanticSearchPort"]
    DP["DuplicateDetectorPort<br/>(sin adaptador aún)"] -.-> SVC
    SP --> PV["PgVectorIncidentSemanticStore<br/>(outbound)"]
    PV --> EMB["EmbeddingProvider<br/>(Gemini por defecto)"]
    PV --> PG[("PostgreSQL<br/>+ extensión vector")]
```

El puerto queda en la aplicación y los modelos de coincidencia y de resultado en el dominio como
registros de datos congelados: ni vectores ni proveedores cruzan hacia dentro. El adaptador
mantiene la conexión diferida y crea la extensión antes de registrar el tipo en el driver, de modo
que instanciarlo no exige servidor. El proveedor de embeddings también se construye de forma
perezosa y es sustituible, lo que preserva la regla de que la suite corre sin red ni credenciales.

La detección automática de duplicados se declara como puerto separado y permanece sin adaptador: la
decisión de marcar un duplicado combina recuperación semántica con criterio adicional y merece su
propia decisión cuando se implemente.
---
## 4. Consecuencias y Trade-offs
- **Positivas**: el índice vectorial comparte motor, respaldo y operación con los incidentes; la
  recuperación por similitud es una consulta SQL indexada, no un recorrido en memoria; el dominio
  permanece puro y la frontera se verifica con la prueba de arquitectura; el proveedor de
  embeddings es reemplazable sin tocar el puerto.
- **Negativas / Trade-offs**: el motor de base de datos deja de ser la imagen estándar y pasa a
  requerir la extensión `vector`, lo que condiciona cualquier despliegue futuro; la indexación
  depende de un servicio externo con latencia, cuota y credencial, y un fallo suyo no debe degradar
  las operaciones que no buscan similitud; la dimensión del vector queda fijada en el esquema, así
  que cambiar de modelo exige migración; y la recuperación semántica es probabilística, por lo que
  nunca sustituye por sí sola la clave determinista ni la revisión humana.
