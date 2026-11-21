# ADR-002: Cálculo determinista de SLA en horario hábil y persistencia de escalamiento

* **Estado**: Aceptado
* **Fecha**: 2026-11-17
* **Autor(es)**: Equipo de Ingeniería IncidentOps
* **Componentes Afectados**: [`src/sla_calculator.py`]

## 1. Contexto y Problema

La función `evaluate_sla_status` en `src/sla_calculator.py` evalúa el tiempo transcurrido de un incidente respecto a su regla `SLARule` definida en `SLA_POLICY_TABLE`. Actualmente existen dos defectos críticos en su implementación:

1. **Cálculo continuo 24/7 para severidades de horario hábil (`P2` y `P3`)**: El código calcula `elapsed_minutes` mediante la diferencia total de segundos entre `created_at` y `end_time` (`int((end_time - incident.created_at).total_seconds() // 60)`), ignorando el atributo `rule.operates_24x7` (marcado con `TODO(week-1-taller)`). Como resultado, los incidentes `P2` (`max_resolution_minutes=480`, `operates_24x7=False`) y `P3` (`max_resolution_minutes=1440`, `operates_24x7=False`) consumen tiempo de SLA durante las noches y los fines de semana, provocando falsos incumplimientos (`is_breached=True`).
2. **Pérdida de la bandera de escalamiento tras el incumplimiento**: La expresión actual de `requires_escalation` incluye la condición `and not is_breached`. En consecuencia, cuando un incidente no resuelto supera el 100% de su tiempo permitido, `requires_escalation` pasa de `True` a `False`, ocultando incidentes vencidos que aún requieren atención.

Adicionalmente, el motor de IncidentOps debe permanecer 100% determinista, sin modelos de aprendizaje automático ni dependencias externas de calendarios (utilizando exclusivamente el módulo estándar `datetime` de Python), respetando el horario hábil de lunes a viernes de `08:00` a `18:00` (600 minutos por día hábil, sin descontar tiempo en sábados ni domingos) con complejidad $O(1)$ para `P0`/`P1` y $O(D)$ para `P2`/`P3`.

## 2. Opciones Consideradas

1. **Opción A — Iteración diaria por intersección de ventanas hábiles ($O(D)$)**:
* **Ventajas**: Complejidad lineal respecto al número de días calendario $D$ entre `created_at` y `end_time`; implementación determinista y legible en menos de 20 líneas usando únicamente `datetime` estándar; preserva `tzinfo` y acumula segundos exactos antes de truncar con `// 60`; extensible a feriados futuros sin alterar fórmulas matemáticas.
* **Desventajas**: Requiere iterar día por día en incidentes `P2`/`P3` abiertos durante periodos prolongados frente a una fórmula de tiempo constante.


2. **Opción B — Aritmética cerrada por semanas ($O(1)$)**:
* **Ventajas**: Tiempo de ejecución constante $O(1)$ independientemente de la duración del incidente.
* **Desventajas**: Alta complejidad al realizar el *clamping* de bordes cuando la creación o el cierre ocurren fuera de turno o en fin de semana; muy propensa a errores *off-by-one* e inflexible para incorporar días no hábiles adicionales en el futuro.


3. **Opción C — Iteración minuto a minuto ($O(M)$)**:
* **Ventajas**: Lógica elemental basada en verificar minuto a minuto si la marca de tiempo cae dentro del horario hábil.
* **Desventajas**: Ineficiencia computacional innecesaria (hasta 1440 pasos por día frente a 1 paso diario en $O(D)$) y pérdida de precisión en los segundos parciales de los extremos del intervalo.



*(Nota: Se descartó también el uso de librerías externas de calendarios debido a que introducen dependencias pesadas y opacidad en el manejo de límites abiertos/cerrados para una regla fija).*

## 3. Decisión Arquitectónica

Se elige la **Opción A (Iteración diaria $O(D)$ con `datetime` estándar)** para incidentes con `operates_24x7=False` (`P2` y `P3`), manteniendo el cálculo continuo en $O(1)$ para incidentes con `operates_24x7=True` (`P0` y `P1`), y corrigiendo la condición de `requires_escalation`:

* **Severidades `P0`/`P1` (`operates_24x7=True`) — $O(1)$**: Se conserva el cálculo directo `(end_time - incident.created_at).total_seconds() // 60`.
* **Severidades `P2`/`P3` (`operates_24x7=False`) — $O(D)$**: Se itera día calendario por día desde `created_at.date()` hasta `end_time.date()`. Para cada día hábil de lunes a viernes (`weekday() < 5`), se construyen los límites `08:00` y `18:00` heredando el `tzinfo` de los timestamps de entrada, se calcula la intersección `[max(created_at, 08:00), min(end_time, 18:00)]` y, si es positiva, se acumulan sus segundos. Al finalizar el ciclo se aplica la división entera `// 60` para obtener `elapsed_minutes`.
* **Persistencia de escalamiento (`requires_escalation`)**: Se elimina `not is_breached` de la condición. Un incidente no resuelto (`incident.status != "RESOLVED"`) requiere escalamiento si alcanzó el umbral preventivo del 75% (`elapsed_minutes >= escalation_limit`) **o** si ya incumplió su SLA (`is_breached=True`).

```mermaid
flowchart TD
    A["Inicio: evaluate_sla_status(incident, reference_time)"] --> B["Obtener SLARule para incident.severity"]
    B --> C["end_time = incident.resolved_at or reference_time"]
    C --> D{"end_time < incident.created_at?"}
    D -- "Sí" --> E["Lanzar ValueError"]
    D -- "No" --> F{"rule.operates_24x7?"}
    F -- "True (P0 / P1) [O(1)]" --> G["delta_seconds = (end_time - created_at).total_seconds()"]
    G --> H["elapsed_minutes = int(delta_seconds // 60)"]
    F -- "False (P2 / P3) [O(D)]" --> I["Iterar día d desde created_at.date() hasta end_time.date()"]
    I --> J{"d.weekday() < 5? (Lunes-Viernes)"}
    J -- "No (Sábado/Domingo)" --> K["Sumar 0 segundos"]
    J -- "Sí" --> L["Ventana hábil con tzinfo: [08:00, 18:00]"]
    L --> M["Intersección: [max(created_at, 08:00), min(end_time, 18:00)]"]
    M --> N["Acumular segundos positivos de intersección"]
    K --> O{"Más días hasta end_time?"}
    N --> O
    O -- "Sí" --> I
    O -- "No" --> P["elapsed_minutes = int(total_business_seconds // 60)"]
    H --> Q["remaining_minutes = max_resolution_minutes - elapsed_minutes"]
    P --> Q
    Q --> R["is_breached = elapsed_minutes > max_resolution_minutes"]
    R --> S["escalation_limit = int(max_resolution_minutes * escalation_threshold_ratio)"]
    S --> T{"status != 'RESOLVED' AND (elapsed_minutes >= escalation_limit OR is_breached)?"}
    T -- "Sí" --> U["requires_escalation = True"]
    T -- "No" --> V["requires_escalation = False"]
    U --> W["Retornar SLAEvaluation"]
    V --> W

```

## 4. Consecuencias e Impacto

* **Positivas**:
* **Exactitud y determinismo**: Los tiempos de `P2` (480 min) y `P3` (1440 min) reflejan estrictamente jornadas hábiles de 600 minutos (L-V 08:00–18:00), acumulando segundos exactos antes de convertir a minutos enteros.
* **Cero dependencias externas**: Se mantiene el uso exclusivo de `datetime` estándar y soporte nativo de `tzinfo`.
* **Rendimiento predecible**: Operaciones críticas (`P0`/`P1`) permanecen en $O(1)$ y las evaluaciones de horario hábil (`P2`/`P3`) escalan linealmente en $O(D)$ con un costo despreciable por día.
* **Continuidad operativa en alertas**: Los incidentes vencidos (`is_breached=True`) que siguen abiertos conservan `requires_escalation=True` hasta ser marcados como `RESOLVED`.


* **Negativas / Trade-offs**:
* En incidentes `P2`/`P3` abiertos durante varios meses o años ($D$ elevado), el tiempo de ejecución crece linealmente con el número de días calendario recorridos.
* El modelo asume una semana laboral fija de lunes a viernes sin calendario de días feriados, aunque el diseño iterativo por día permite incorporar un conjunto de fechas festivas en iteraciones posteriores sin cambiar la arquitectura.


* **Verificación**:
La implementación se validará ejecutando `uv run python -m src.sla_calculator` con los siguientes casos borde:
1. **(a) Creación viernes fuera de turno y evaluación lunes en turno**: Incidente `P2` creado el viernes a las `18:30` y evaluado el lunes a las `08:30`; debe registrar exactamente `30` minutos transcurridos (ignorando el cierre del viernes y todo el fin de semana).
2. **(b) Creación en sábado**: Incidente `P2` creado el sábado (por ejemplo, `10:00`); evaluado el domingo debe registrar `0` minutos transcurridos, y evaluado el lunes a las `09:00` debe registrar exactamente `60` minutos.
3. **(c) Cruce de múltiples fines de semana**: Incidente `P2` o `P3` cuyo intervalo abarca dos o más fines de semana completos; debe sumar `0` minutos en cada sábado/domingo y exactamente `600` minutos por cada jornada hábil completa de lunes a viernes.
4. **(d) Contraste `P0` (24/7) vs `P2` (horario hábil) en el mismo intervalo**: Evaluación de un incidente `P0` y otro `P2` creados y evaluados en exactamente las mismas marcas de tiempo incluyendo horario nocturno y fin de semana, verificando que `P0` contabiliza el total de minutos calendario ($O(1)$) mientras `P2` contabiliza únicamente la fracción dentro de L-V `08:00–18:00` ($O(D)$).
5. **(e) Persistencia de escalamiento en SLA incumplido**: Incidente abierto (`status != "RESOLVED"`) cuyo `elapsed_minutes` supera `max_resolution_minutes` (`is_breached=True`), verificando que `requires_escalation` permanece `True` (y pasa a `False` únicamente cuando `status == "RESOLVED"`).
