# Bitácora de Ingeniería de Prompts y Contexto — Semana 1 (`CONTEXT_LOG.md`)

**Estudiante(s)**: `Juan David Vásquez Pinzón`  
**Fecha**: `2026-11-17`  
**Modelos / Asistentes Utilizados**: `Gemini 4 Hydrogen Thinking` (razonamiento — plan Plus universitario), `Gemini automático low reason` (plan free), `Gemini 3.5 Flash Lite` (usuarios anónimos)

---

## 1. De Prompts Pobres a Técnicas Clásicas de *Prompt Engineering* (Reto 1: `src/triage_rules.py`)

### 1.1 Diagnóstico de un Prompt Pobre y Ambiguo
Analiza el siguiente prompt deficiente para el Reto 1:
> *"El archivo `triage_rules.py` funciona mal con algunos tickets del JSON. Agrégale el equipo recomendado y una clave para duplicados, y no pongas P0 cuando no sea urgente."*

Documenta al menos **3 modos de fallo o ambigüedades** de este prompt (p. ej., ausencia de contexto de dominio, restricciones negativas difusas, falta de enumeración de equipos válidos o ausencia de ejemplos canónicos):
1. `En terminos de ambigüedad no especificamos qué es "funciona mal", el modelo no sabe que es "funcionar mal" y es algo que solo nosotros sabemos y debemos explicarle al modelo.`
2. `No le damos el código al modelo, por lo que carece no solo de contexto sino de unas bases sobre las cuales trabajar`
3. `Uno de los fallos más relevantes es el decirle al modelo que no hacer, cuando lo ideal sería decirle qué hacer`
4. `No se enumeran los valores válidos: "el equipo recomendado" no menciona los 4 equipos válidos (Backend-Core, Platform-SRE, Data-DBA, Security-IAM) y "una clave para duplicados" no define el formato <component>:<symptom_category>. Sin un vocabulario cerrado, el modelo inventa valores.`
5. `No incluye ejemplos canónicos (Few-Shot): no muestra ni una clasificación correcta esperada ni un par de duplicados de referencia, así que el modelo no tiene un patrón contra el cual verificar el formato de su salida.`

### 1.2 Uso de *Self-Consistency*, *Chain-of-Thought* y *Few-Shot Prompting*
- ¿Cómo utilizaste *Chain-of-Thought* (`<analysis>`) y *Self-Consistency* (múltiples consultas independientes) para definir las reglas de clasificación de los casos ambiguos (`INC-1002`, `INC-1007`, `INC-1009`) y la agrupación de duplicados (`INC-1001`/`INC-1006` e `INC-1003`/`INC-1008`)?

`Utilicé el prompt mejorado con *Chain-of-Thought* y *Self-Consistency* para este punto, utilicé este prompt en tres diferentes sesiones y comparé los resultados, puedo ver que no hay consolidado en el caso INC-1007, donde dos chats lo clasifican como P0, y otro como P1. Uno de los chats además categorizó para que esté en ambos Security-IAM y Backend-Code, mientras los otros dos solo a Security-IAM. Todo esto demuestra que estos resultados no son deterministas.`

- Copia el prompt mejorado que empleaste aplicando las técnicas clásicas (`<role>`, `<domain_rules>` con justificación del *porqué*, `<examples>` *Few-Shot* y `<task>`):

```xml
<role>
Eres un ingeniero senior de Python especializado en sistemas de confiabilidad (SRE)
y motores de triaje deterministas para plataformas de gestión de incidentes.
</role>

<context>
<lsp_context symbol="classify_incident_report">
  <!-- 1. Definiciones de Tipos y Políticas (LSP Hover / Type Definition) -->
# [LSP textDocument/hover type] src/models.py:12
class SLARule:
    """Define el acuerdo de nivel de servicio (SLA) para un nivel de severidad."""

    severity: SeverityLevel
    max_resolution_minutes: int
    operates_24x7: bool
    escalation_threshold_ratio: float = 0.75

# [LSP textDocument/hover type] src/models.py:22
class Incident:
    """Representa un incidente registrado en la plataforma IncidentOps."""

    incident_id: str
    title: str
    component: str
    severity: SeverityLevel
    status: IncidentStatus
    created_at: datetime
    resolved_at: Optional[datetime] = None

# [LSP textDocument/hover type] src/models.py:35
class SLAEvaluation:
    """Resultado determinista de la evaluación de SLA de un incidente."""

    incident_id: str
    severity: SeverityLevel
    elapsed_minutes: int
    allowed_minutes: int
    remaining_minutes: int
    is_breached: bool
    requires_escalation: bool

# [LSP textDocument/hover type] src/models.py:48
class TriageResult:
    """Resultado estructurado producido por el clasificador de triaje con IA."""

    incident_id: str
    severity: SeverityLevel
    component: str
    rationale: str
    consistency_ratio: float = 1.0

# [LSP textDocument/hover symbol] src/sla_calculator.py:17
SLA_POLICY_TABLE: Dict[SeverityLevel, SLARule] = {
    "P0": SLARule(severity="P0", max_resolution_minutes=60, operates_24x7=True),
    "P1": SLARule(severity="P1", max_resolution_minutes=240, operates_24x7=True),
    "P2": SLARule(severity="P2", max_resolution_minutes=480, operates_24x7=False),
    "P3": SLARule(severity="P3", max_resolution_minutes=1440, operates_24x7=False),
}

  <!-- 2. Definición Exacta del Símbolo (LSP GoToDefinition) -->
# [LSP textDocument/definition] src/triage_rules.py:27
def classify_incident_report(incident_id: str, raw_text: str) -> TriageResult:
    """Clasifica un reporte de incidente aplicando reglas heurísticas iniciales.

    DEUDA TÉCNICA INTENCIONAL:
    - Evalúa palabras sueltas ("hoy", "urgente") antes de analizar el impacto real
      (caída global vs. cuenta individual vs. entorno de staging).
    - No normaliza componentes ni identifica el equipo de guardia correspondiente.
    """
    text_lower = raw_text.lower()

    # Bug de diseño: si un usuario dice "necesito acceder hoy" por su cuenta bloqueada,
    # se dispara como P0 antes de verificar si es una caída global o un caso individual.
    if "urgente" in text_lower or "hoy" in text_lower or "502" in text_lower:
        severity: SeverityLevel = "P0"
    elif "94%" in text_lower or "timeout" in text_lower:
        severity = "P1"
    elif "lenta" in text_lower or "segundos" in text_lower:
        severity = "P2"
    else:
        severity = "P3"

    if "pago" in text_lower or "cobro" in text_lower or "tarjeta" in text_lower:
        component = "payments-gateway"
    elif "cuenta" in text_lower or "ingresar" in text_lower:
        component = "auth-identity"
    elif "postgresql" in text_lower or "conexiones" in text_lower:
        component = "database-cluster"
    elif "certificado" in text_lower or "tls" in text_lower:
        component = "infra-certificates"
    elif "botón" in text_lower or "color" in text_lower:
        component = "frontend-ui"
    else:
        component = "reporting-api"

    return TriageResult(
        incident_id=incident_id,
        severity=severity,
        component=component,
        rationale=f"Clasificación heurística legacy asignada a {component} ({severity}).",
    )

  <!-- 3. Referencias de Invocación en el Proyecto (LSP FindReferences) -->
# [LSP textDocument/references] src/triage_rules.py:77
  L76:     for item in incidents:
  L77:         result = classify_incident_report(item["id"], item["raw_text"])
  L78:         snippet = item["raw_text"][:45] + "..." if len(item["raw_text"]) > 45 else item["raw_text"]
</lsp_context>


Y estos son los 10 incidentes de data/sample_incidents.json:
[
  {
    "id": "INC-1001",
    "reporter": "carlos.mendoza@clientes-corp.com",
    "created_at": "2026-11-05T08:15:00",
    "raw_text": "URGENTE: El gateway de pagos devuelve HTTP 502 Bad Gateway en todas las transacciones con tarjeta de crédito desde hace 12 minutos. Ningún comercio puede cobrar."
  },
  {
    "id": "INC-1002",
    "reporter": "ana.gomez@clientes-corp.com",
    "created_at": "2026-11-05T09:10:00",
    "raw_text": "He intentado ingresar a mi cuenta tres veces y ahora aparece bloqueada. Necesito acceder hoy mismo porque debo enviar el informe de cierre a la junta directiva."
  },
  {
    "id": "INC-1003",
    "reporter": "soporte-nivel1@incidentops.internal",
    "created_at": "2026-11-05T10:05:00",
    "raw_text": "El dashboard de reportes históricos tarda cerca de 4.5 segundos en cargar cuando un cliente tiene más de 10,000 órdenes registradas. No da error, pero la experiencia es muy lenta."
  },
  {
    "id": "INC-1004",
    "reporter": "luis.torres@logistica-express.co",
    "created_at": "2026-11-05T11:20:00",
    "raw_text": "Sería excelente si pudieran cambiar el color del botón de exportar CSV a verde oscuro porque el gris actual casi no resalta en mi monitor secundario."
  },
  {
    "id": "INC-1005",
    "reporter": "alertas-monitoreo@incidentops.internal",
    "created_at": "2026-11-05T11:45:00",
    "raw_text": "El nodo primario de PostgreSQL muestra un uso de conexiones del 94% y timeouts intermitentes en el pool de conexiones del servicio de facturación."
  },
  {
    "id": "INC-1006",
    "reporter": "maria.rodriguez@retail-latam.com",
    "created_at": "2026-11-05T13:00:00",
    "raw_text": "Otra vez cayó la pasarela de cobros con tarjeta, a nuestros clientes les sale error 502 al intentar pagar el carrito de compras."
  },
  {
    "id": "INC-1007",
    "reporter": "auditoria@seguridad-fin.com",
    "created_at": "2026-11-05T14:30:00",
    "raw_text": "Detectamos que al cambiar el parámetro company_id en la URL del reporte PDF se pueden visualizar facturas pertenecientes a otra organización."
  },
  {
    "id": "INC-1008",
    "reporter": "pedro.sanchez@ventas-norte.com",
    "created_at": "2026-11-05T15:10:00",
    "raw_text": "El listado de planes e historial tarda más de 3 segundos en responder cada vez que abrimos la pestaña de clientes corporativos con más de 10,000 registros."
  },
  {
    "id": "INC-1009",
    "reporter": "elena.vargas@contabilidad-global.com",
    "created_at": "2026-11-05T16:40:00",
    "raw_text": "La exportación mensual a Excel se queda pensando unos 20 segundos pero al final sí descarga el archivo completo. Hoy tenemos cierre contable y nos preocupa que falle más tarde."
  },
  {
    "id": "INC-1010",
    "reporter": "devops-ci@incidentops.internal",
    "created_at": "2026-11-05T17:25:00",
    "raw_text": "El certificado TLS del entorno de staging vencerá en 14 días. Requiere rotación programada antes del próximo sprint."
  }
]


</context>

<domain_rules>
Severidades (el "por qué" de cada nivel — clasifica por impacto real, nunca por
palabras sueltas como "hoy" o "urgente"):
- P0: caída total o brecha de seguridad activa en producción que afecta a TODOS los
  clientes o bloquea el flujo crítico de ingresos (ej. 502 en todos los cobros,
  exposición de datos entre tenants). SLA 60 min, 24x7.
- P1: degradación severa con riesgo inminente de caída o incidente de seguridad
  confirmado sin explotación masiva activa. SLA 240 min, 24x7.
- P2: degradación de rendimiento parcial sin errores, acotada a un segmento de
  clientes. SLA 480 min, horario hábil.
- P3: solicitud individual de un usuario o tarea programada sin impacto de
  producción. SLA 1440 min, horario hábil.

Equipos válidos (valor ÚNICO por incidente):
- Backend-Core: lógica de servicios y endpoints (payments-gateway, reporting-api).
- Platform-SRE: infraestructura, certificados, ingress.
- Data-DBA: base de datos PostgreSQL, conexiones, índices.
- Security-IAM: autenticación, autorización, brechas de datos, bloqueo de cuentas.

duplicate_group_key: clave normalizada "<component>:<symptom_category>" con
vocabulario CERRADO de symptom_category. Claves canónicas obligatorias:
- payments-gateway:http-502-outage
- auth-identity:account-lockout
- reporting-api:high-latency-large-dataset
- reporting-api:idor-cross-tenant-exposure
- reporting-api:slow-excel-export
- database-cluster:connection-pool-exhaustion
- infra-certificates:tls-certificate-expiry
- frontend-ui:ui-styling-request
Dos tickets son duplicados si y solo si comparten exactamente la misma clave.
</domain_rules>

<examples>
Ejemplo 1 (duplicados + P0 por impacto global):
  INC-1001: "URGENTE: El gateway de pagos devuelve HTTP 502 en todas las
  transacciones... Ningún comercio puede cobrar."
  → severity=P0, component=payments-gateway, recommended_team=Backend-Core,
    duplicate_group_key=payments-gateway:http-502-outage
  INC-1006: "Otra vez cayó la pasarela de cobros con tarjeta... error 502 al pagar."
  → MISMA clave que INC-1001 → duplicados del mismo problema subyacente.

Ejemplo 2 (brecha de seguridad SIN palabras de disponibilidad — el caso que el
motor actual clasifica como P3 por omisión):
  INC-1007: "al cambiar el parámetro company_id en la URL del reporte PDF se
  pueden visualizar facturas pertenecientes a otra organización."
  → severity=P0 (exposición cross-tenant activa de datos financieros),
    component=reporting-api, recommended_team=Security-IAM (con colaboración de
    Backend-Core mencionada SOLO en el rationale),
    duplicate_group_key=reporting-api:idor-cross-tenant-exposure
</examples>

<task>
Refactoriza de forma determinista (heurísticas legibles, sin ML ni librerías
externas) los archivos src/models.py y src/triage_rules.py:

1. En src/models.py: extiende TriageResult con los campos recommended_team
   (uno de los 4 equipos válidos) y duplicate_group_key (str).
2. En src/triage_rules.py: reescribe classify_incident_report para que:
   a) Clasifique la severidad según el impacto real (radio de afectación,
      caída global vs. cuenta individual vs. entorno de staging, brechas de
      seguridad), NO según palabras sueltas como "hoy" o "urgente".
   b) Detecte exposición de datos entre organizaciones (menciones a company_id,
      facturas/datos de otra organización/empresa) como incidente de seguridad P0.
   c) Asigne recommended_team según el mapeo componente→equipo.
   d) Genere duplicate_group_key usando exclusivamente el vocabulario cerrado
      de <domain_rules>.
3. Actualiza _run_triage_audit para imprimir también recommended_team y
   duplicate_group_key, y al final un resumen que agrupe los tickets por
   duplicate_group_key evidenciando los duplicados.

Entrega el código completo de ambos archivos. Verificaré con
`uv run python -m src.triage_rules` que los 10 incidentes clasifiquen así:
INC-1001/1006 → P0/payments-gateway/Backend-Core (duplicados),
INC-1002 → P3/auth-identity/Security-IAM,
INC-1003/1008 → P2/reporting-api/Backend-Core (duplicados),
INC-1004 → P3/frontend-ui/Backend-Core,
INC-1005 → P1/database-cluster/Data-DBA,
INC-1007 → P0/reporting-api/Security-IAM,
INC-1009 → P2/reporting-api/Backend-Core,
INC-1010 → P3/infra-certificates/Platform-SRE.
</task>
```

`Quiero aprovechar y añadir algo a esta bitácora, y es que usando este prompt con las mejores prácticas no resultó infalible, de hecho, el modelo tocó secciones del código en models.py que que no tenía necesidad de hacerlo y peor, que no tenía permiso de modificar. Es exactamente el riesgo que describen los artículos de Context Engineering, el modelo hizo scope creep sobre un tipo compartido que no le pedimos tocar, y la verificación determinista local (grep de dependientes + type check) lo detectó.`

`Me tocó hacer un rollback de esta línea de código manualmente:`

```python
# Cambio Innecesario que hizo el modelo de IA
IncidentStatus = Literal["open", "investigating", "mitigated", "resolved"] 
# Estado inicial, con mayúsculas
IncidentStatus = Literal["OPEN", "IN_PROGRESS", "ESCALATION_REQUIRED", "RESOLVED"]
```

---

## 2. Flujo Explorar $\rightarrow$ Destilar $\rightarrow$ Ejecutar en Contexto Limpio (Reto 2: Cálculo de SLA en Horario Hábil y ADR-002)

### 2.1 Exploración de Diseño (Sin Generar Código Aún) y Destilación
- **Objetivo explorado**: Diseño del algoritmo de cálculo de SLA en horario hábil (`P2`/`P3`, Lunes–Viernes 08:00–18:00) vs. 24/7 (`P0`/`P1`) y regla de escalamiento preventivo al 75%.
- **Síntesis de tu exploración de alternativas y resumen destilado (máx. 10 líneas)**:

Dudas e hipótesis:

```
1. ¿Qué pasa si un incidente P2 se crea un viernes a las 18:30 (fuera de ventana hábil) y se evalúa el lunes a las 08:30? ¿Cuántos minutos hábiles deben contarse?
2. ¿Qué pasa si se crea un sábado? ¿Y si el intervalo cruza múltiples fines de semana?
3. ¿Cómo mantener el algoritmo simple, legible y O(D) (donde D es el número de días entre creación y evaluación) sin librerías externas pesadas?
4. El código actual apaga requires_escalation cuando is_breached=True (condición `not is_breached`). Según la política, un incidente no resuelto que alcanzó o superó el 75% de su SLA, O que ya incumplió, debe reflejar escalamiento. ¿Cómo debe comportarse requires_escalation tras la brecha?
5. ¿Qué opciones de diseño consideras (p. ej., iterar día por día vs. cálculo aritmético por semanas completas) y cuáles descartas por complejidad?
```

Salida compactada del modelo

```
**Decisión acordada (`evaluate_sla_status`):**

* **P0/P1 (`operates_24x7=True`):** Mantener cálculo continuo en $O(1)$ mediante diferencia de segundos totales (`// 60`).
* **P2/P3 (`operates_24x7=False`):** Iteración diaria en $O(D)$ con `datetime` estándar, acumulando segundos hábiles por intersección `[max(created_at, 08:00), min(end_time, 18:00)]` solo en L-V (`weekday < 5`), heredando `tzinfo` y aplicando `// 60` al final.
* **Escalamiento (`requires_escalation`):** Eliminar `not is_breached`; mantenerla `True` si `status != "RESOLVED"` y (`elapsed_minutes >= escalation_limit` o `is_breached`).
**Opciones descartadas:**
* **Aritmética cerrada por semanas $O(1)$:** Alta complejidad de *clamping* en bordes de fin de semana/fuera de turno, propensa a bugs *off-by-one* e inflexible ante futuros feriados.
* **Iteración minuto a minuto $O(M)$:** Ineficiencia innecesaria (1440x más pasos por día que $O(D)$) y pérdida de precisión en segundos parciales.
* **Librerías externas de calendarios:** Añaden dependencias pesadas y opacidad en límites abiertos/cerrados para una regla fija de <20 líneas.
```

A mi parecer, siento que una comprensión de contexto tan abrupta podría hacer que las siguientes instrucciones que se le den al nuevo chat no sean lo suficientemente claras o no cumplan con los requisitos, aunque pueda que se pueda remediar haciendo un buen contexto

### 2.2 Ejecución con Contexto Curado en Nuevo Chat Limpio (*Context Engineering*)
Copia el prompt estructurado con etiquetas XML que utilizaste en un nuevo chat limpio para generar el **ADR (`docs/adr/002-calculo-sla-horario-habil.md`)** y la refactorización de `src/sla_calculator.py`:

```xml
<context>
<lsp_context symbol="evaluate_sla_status">
  <!-- 1. Definiciones de Tipos y Políticas (LSP Hover / Type Definition) -->
# [LSP textDocument/hover type] src/models.py:33
class SLARule:
    """Define el acuerdo de nivel de servicio (SLA) para un nivel de severidad."""

    severity: SeverityLevel
    max_resolution_minutes: int
    operates_24x7: bool
    escalation_threshold_ratio: float = 0.75

# [LSP textDocument/hover type] src/models.py:43
class Incident:
    """Representa un incidente registrado en la plataforma IncidentOps."""

    incident_id: str
    title: str
    component: str
    severity: SeverityLevel
    status: IncidentStatus
    created_at: datetime
    resolved_at: Optional[datetime] = None

# [LSP textDocument/hover type] src/models.py:56
class SLAEvaluation:
    """Resultado determinista de la evaluación de SLA de un incidente."""

    incident_id: str
    severity: SeverityLevel
    elapsed_minutes: int
    allowed_minutes: int
    remaining_minutes: int
    is_breached: bool
    requires_escalation: bool

# [LSP textDocument/hover type] src/models.py:69
class TriageResult:
    """Resultado estructurado producido por el clasificador de triaje determinista."""

    incident_id: str
    severity: SeverityLevel
    component: str
    recommended_team: TeamName
    duplicate_group_key: str
    rationale: str
    consistency_ratio: float = 1.0

    def __post_init__(self) -> None:
        if self.recommended_team not in VALID_TEAMS:
            raise ValueError(f"Equipo recomendado inválido: {self.recommended_team}")
        if self.duplicate_group_key not in VALID_DUPLICATE_GROUP_KEYS:
            raise ValueError(
                f"Clave duplicate_group_key fuera del vocabulario cerrado: {self.duplicate_group_key}"
            )

# [LSP textDocument/hover symbol] src/sla_calculator.py:17
SLA_POLICY_TABLE: Dict[SeverityLevel, SLARule] = {
    "P0": SLARule(severity="P0", max_resolution_minutes=60, operates_24x7=True),
    "P1": SLARule(severity="P1", max_resolution_minutes=240, operates_24x7=True),
    "P2": SLARule(severity="P2", max_resolution_minutes=480, operates_24x7=False),
    "P3": SLARule(severity="P3", max_resolution_minutes=1440, operates_24x7=False),
}

  <!-- 2. Definición Exacta del Símbolo (LSP GoToDefinition) -->
# [LSP textDocument/definition] src/sla_calculator.py:25
def get_sla_rule_for_severity(severity: SeverityLevel) -> SLARule:
    """Obtiene la regla de SLA aplicable a una severidad validada contra la tabla."""
    if severity not in SLA_POLICY_TABLE:
        raise ValueError(f"Severidad no válida: {severity}")
    return SLA_POLICY_TABLE[severity]

# [LSP textDocument/definition] src/sla_calculator.py:32
def evaluate_sla_status(incident: Incident, reference_time: datetime) -> SLAEvaluation:
    """Evalúa si un incidente ha incumplido su SLA o requiere escalamiento preventivo.

    Args:
        incident: Entidad del incidente a evaluar.
        reference_time: Marca de tiempo actual o de cierre contra la cual medir.

    Returns:
        SLAEvaluation con los minutos transcurridos, restantes y banderas de estado.
    """
    rule = get_sla_rule_for_severity(incident.severity)
    end_time = incident.resolved_at or reference_time

    if end_time < incident.created_at:
        raise ValueError("El tiempo de referencia no puede ser anterior a la creación.")

    # TODO(week-1-taller): Cuando rule.operates_24x7 es False (P2 y P3), solo deben
    # contabilizarse los minutos dentro del horario hábil (Lunes-Viernes 08:00-18:00).
    delta_seconds = (end_time - incident.created_at).total_seconds()
    elapsed_minutes = int(delta_seconds // 60)

    remaining_minutes = rule.max_resolution_minutes - elapsed_minutes
    is_breached = elapsed_minutes > rule.max_resolution_minutes

    escalation_limit = int(rule.max_resolution_minutes * rule.escalation_threshold_ratio)
    requires_escalation = (
        incident.status != "RESOLVED"
        and not is_breached
        and elapsed_minutes >= escalation_limit
    )

    return SLAEvaluation(
        incident_id=incident.incident_id,
        severity=incident.severity,
        elapsed_minutes=elapsed_minutes,
        allowed_minutes=rule.max_resolution_minutes,
        remaining_minutes=remaining_minutes,
        is_breached=is_breached,
        requires_escalation=requires_escalation,
    )

  <!-- 3. Referencias de Invocación en el Proyecto (LSP FindReferences) -->
# [LSP textDocument/references] src/incident_repository.py:146
  L145:             )
  L146:             sla_eval = evaluate_sla_status(incident, reference_time=reference_time)
  L147:             results.append(

# [LSP textDocument/references] src/sla_calculator.py:87
  L86:     monday_morning = datetime(2026, 11, 9, 9, 0, 0)
  L87:     evaluation = evaluate_sla_status(sample_incident, reference_time=monday_morning)
  L88: 
</lsp_context>


Plantilla oficial de ADRs de IncidentOps (docs/adr/000-template.md):
---
# ADR-000: [Título Corto de la Decisión Arquitectónica]

- **Estado**: Propuesto | Aceptado | Reemplazado
- **Fecha**: YYYY-MM-DD
- **Autor(es)**: [Nombre del Ingeniero / Equipo]
- **Componentes Afectados**: [`src/...`]

## 1. Contexto y Problema
[Descripción del problema, limitaciones del código y restricciones]

## 2. Opciones Consideradas
1. **Opción A — [Nombre]**: Ventajas / Desventajas
2. **Opción B — [Nombre]**: Ventajas / Desventajas
3. **Opción C — [Nombre]**: Ventajas / Desventajas

## 3. Decisión Arquitectónica
[Opción elegida y por qué. Incluir diagrama Mermaid]

## 4. Consecuencias e Impacto
- **Positivas**: ...
- **Negativas / Trade-offs**: ...
- **Verificación**: ...
---
</context>

<decision_summary>
**Decisión acordada (`evaluate_sla_status`):**

* **P0/P1 (`operates_24x7=True`):** Mantener cálculo continuo en $O(1)$ mediante diferencia de segundos totales (`// 60`).
* **P2/P3 (`operates_24x7=False`):** Iteración diaria en $O(D)$ con `datetime` estándar, acumulando segundos hábiles por intersección `[max(created_at, 08:00), min(end_time, 18:00)]` solo en L-V (`weekday < 5`), heredando `tzinfo` y aplicando `// 60` al final.
* **Escalamiento (`requires_escalation`):** Eliminar `not is_breached`; mantenerla `True` si `status != "RESOLVED"` y (`elapsed_minutes >= escalation_limit` o `is_breached`).
**Opciones descartadas:**
* **Aritmética cerrada por semanas $O(1)$:** Alta complejidad de *clamping* en bordes de fin de semana/fuera de turno, propensa a bugs *off-by-one* e inflexible ante futuros feriados.
* **Iteración minuto a minuto $O(M)$:** Ineficiencia innecesaria (1440x más pasos por día que $O(D)$) y pérdida de precisión en segundos parciales.
* **Librerías externas de calendarios:** Añaden dependencias pesadas y opacidad en límites abiertos/cerrados para una regla fija de <20 líneas.
</decision_summary>

<constraints>
- Motor 100% determinista, sin ML ni librerías externas (solo datetime estándar).
- Complejidad objetivo: O(D) para P2/P3 (D = días entre creación y evaluación),
  O(1) para P0/P1.
- Horario hábil: Lunes a Viernes 08:00-18:00 (600 min/día); sábados y domingos
  no descuentan tiempo de SLA.
- requires_escalation debe ser True para incidentes no resueltos que alcanzaron
  el 75% de su SLA O que ya lo incumplieron (is_breached=True).
- Sigue exactamente la estructura de la plantilla (4 secciones).
</constraints>

<task>
Redacta el documento docs/adr/002-calculo-sla-horario-habil.md siguiendo la
plantilla de <context> y basándote ÚNICAMENTE en <decision_summary> y
<constraints>:

1. **Sección 1 (Contexto y Problema)**: describe el bug actual (cálculo 24/7 para
   P2/P3) y el requisito de horario hábil.
2. **Sección 2 (Opciones Consideradas)**: presenta las 3 opciones del resumen
   (iteración diaria O(D), aritmética cerrada por semanas O(1), iteración minuto
   a minuto O(M)) con ventajas/desventajas.
3. **Sección 3 (Decisión Arquitectónica)**: justifica la opción elegida e incluye
   un diagrama Mermaid (flowchart TD o stateDiagram-v2) que ilustre el flujo
   completo: evaluación de operates_24x7 → rama 24/7 vs horario hábil → cálculo
   de minutos → transición a escalamiento (75% o brecha).
4. **Sección 4 (Consecuencias e Impacto)**: incluye en "Verificación" una lista
   de al menos 5 casos borde que se probarán con uv run python -m
   src.sla_calculator: (a) P2 creado viernes 18:30 evaluado lunes 08:30,
   (b) P2 creado sábado, (c) intervalo que cruza múltiples fines de semana,
   (d) P0 24/7 vs P2 hábil sobre el mismo intervalo, (e) incidente con SLA
   incumplido que debe mantener requires_escalation=True.

Entrega solo el Markdown del ADR completo, sin explicaciones adicionales.
</task>
```

---

## 3. Tipos de Modelos y Matriz de Decisión Arquitectónica

### 3.1 Comparación de Tipos de Modelos
Compara el comportamiento que observaste al interactuar con:
1. **Modelo Rápido / Estándar (ej. Flash, Mini, Haiku o modo estándar)**:
2. **Modelo de Razonamiento Extendido (*Thinking Model*)**:
- ¿En cuál de las tareas de la semana fue indispensable el modelo de razonamiento y en cuál bastó el modelo rápido?

Repetí el prompt de exploración del Paso 1.2 (mismo `<lsp_context>` + 10 incidentes + `<task>` con razonamiento en `<analysis>`) en tres niveles de modelo y comparé las salidas (evidencia: `1.2_session_1.md` a `1.2_session_3.md` para Hydrogen 4 Thinking, `1.2_low_reason.md` y `1.2_35_flash_lite.md`):

| Aspecto | Gemini 3.5 Flash Lite (rápido) | Gemini automático low reason | Gemini 4 Hydrogen Thinking (razonamiento) |
| :--- | :--- | :--- | :--- |
| Compromiso con la severidad | Duda: "P3 (o P2)", "P0 o P1" | Duda: "P0 / P1", "P3 / No Incidente" | Se compromete con un valor y lo justifica |
| INC-1007 | "P0 o P1" (sin decidir) | "P0 / P1" (sin decidir) | P0 (2/3 sesiones), P1 (1/3) |
| INC-1009 | P2 | "P3 / No Incidente" (diverge del consenso) | P2 (3/3 sesiones) |
| `duplicate_group_key` | Inventa claves: `security:idor-cross-tenant-exposure` (prefijo de componente incorrecto, viola el formato `<component>:...`), `reporting-api:export-timeout-warning` | Inventa: `payments-gateway:gateway-outage-502`, `reporting-api:query-latency-large-datasets`, `reporting-api:idor-unauthorized-access`, `reporting-api:export-delay-non-failing` | Consistente por clave en 2/3 sesiones |
| Equipo asignado | Único y correcto | Duda con equipos duales: "Backend-Core (o Platform-SRE)", "Backend-Core / Data-DBA" | Único, con colaboración solo en el `rationale` |
| Profundidad del razonamiento | Justificaciones breves | Breves/media (incluso rompió la tabla Markdown con `<br>` a media celda) | Blast radius, tríada CIA, implicaciones de SLA |

**¿En cuál tarea fue indispensable el modelo de razonamiento y en cuál bastó el rápido?**

- **Indispensable el razonamiento**: en la exploración de casos ambiguos (Paso 1.2), en el diseño del algoritmo de SLA con casos borde (Paso 2.1) y en la destilación para el ADR. Es el único nivel que *se compromete* con una decisión y la justifica; una exploración que responde "P0 o P1" no sirve para acordar un diseño.
- **Bastaría el rápido**: en la ejecución mecánica del Paso 1.3, porque el prompt ya estaba completamente especificado (vocabulario cerrado + tabla de salidas esperadas): el trabajo intelectual estaba en el prompt, no en el modelo.
- **Hallazgo empírico**: la inestabilidad de `duplicate_group_key` empeora cuanto más débil el modelo, y *ningún* nivel la genera de forma estable. Esto valida el diseño del código final: el vocabulario cerrado con `VALID_DUPLICATE_GROUP_KEYS` en `__post_init__` existe precisamente porque ningún modelo genera claves estables — la IA propone, la validación determinista dispone.
- INC-1007 resultó ambiguo para los 5 chats y los 3 niveles de modelo, lo que confirma que la decisión final (P0) fue una decisión de ingeniería humana, no un consenso de modelo.

### 3.2 Matriz de Decisión Arquitectónica
Para la plataforma *IncidentOps* y su evolución futura, justifica qué paradigma es el adecuado en cada escenario:

| Escenario / Requerimiento | Paradigma Elegido (Código Determinista / ML Clásico / Asistente GenAI en Chat / LLM en Tiempo de Ejecución) | Justificación Técnica (Determinismo, Costo, Latencia, Riesgo de Alucinación) |
| :--- | :--- | :--- |
| 1. Contabilizar minutos hábiles transcurridos y verificar si un ticket superó el 75% de su SLA | **Código Determinista** | Aritmética exacta y auditable con `datetime` estándar: latencia ~0, costo cero por evaluación y riesgo nulo de alucinación. Un LLM aquí sería no determinista, caro e injustificable para una regla fija (así quedó implementado en `evaluate_sla_status`). |
| 2. Explorar casos borde y redactar un ADR antes de modificar la arquitectura de consultas SQL | **Asistente GenAI en Chat** | El razonamiento de diseño (casos borde, trade-offs entre alternativas) es donde el LLM aporta valor; el humano queda en el ciclo y la salida es un documento revisado (el ADR), no código ejecutándose en producción. Fue exactamente el flujo del Paso 2. |
| 3. Detectar anomalías numéricas en millones de métricas de CPU/RAM por minuto | **ML Clásico** | Detección estadística (ej. z-score, isolation forest) que escala a millones de eventos con costo ínfimo por evento y baja latencia; el código determinista no generaliza a patrones no vistos y un LLM sería prohibitivo en costo/latencia a ese volumen. |
| 4. Clasificar reportes de incidentes redactados en lenguaje natural abierto cuando las reglas deterministas no cubren nuevos patrones | **LLM en Tiempo de Ejecución** | Generaliza sobre texto libre donde las heurísticas fallan, pero requiere guardillas deterministas (como `VALID_TEAMS`/`VALID_DUPLICATE_GROUP_KEYS` que validan la salida en `__post_init__`), presupuesto de costo/latencia y revisión humana para casos de alto impacto. |

---

## 4. Economía de Tokens y Curaduría de Contexto con `tiktoken` (LSP vs. `grep`/`read` vs. `glob`/`read`)

### 4.1 Medición Empírica en *IncidentOps*
Completa la tabla con los resultados obtenidos al auditar los símbolos con `uv run python -m src.context_audit --symbol evaluate_sla_status` (y `classify_incident_report`):

**Símbolo `evaluate_sla_status`** (usado en los Pasos 2.1 y 2.2):

| Estrategia de Recolección de Contexto | Alcance (Archivos / Nodos) | Caracteres Totales | Tokens (`tiktoken o200k_base`) | % de Reducción vs. Fuerza Bruta |
| :--- | :--- | :---: | :---: | :---: |
| **1. Fuerza Bruta (`glob` + `read` todo)** | Archivos del alcance de la auditoría (37 archivos) | 226,175 | 52,509 | 0% (Línea base) |
| **2. Búsqueda Textual (`grep` + `read` `.py`)** | Archivos `.py` donde aparece el símbolo (7 archivos) | 52,152 | 11,824 | 77.5% |
| **3. Semántica vía LSP (`definition` + `references` + `hover`)** | Solo definición, tipos asociados y líneas de invocación | 5,854 | 1,436 | **97.3%** |

**Símbolo `classify_incident_report`** (usado en los Pasos 1.2 y 1.3):

| Estrategia de Recolección de Contexto | Alcance (Archivos / Nodos) | Caracteres Totales | Tokens (`tiktoken o200k_base`) | % de Reducción vs. Fuerza Bruta |
| :--- | :--- | :---: | :---: | :---: |
| **1. Fuerza Bruta (`glob` + `read` todo)** | Archivos del alcance de la auditoría (37 archivos) | 226,175 | 52,509 | 0% (Línea base) |
| **2. Búsqueda Textual (`grep` + `read` `.py`)** | Archivos `.py` donde aparece el símbolo (6 archivos) | 48,984 | 10,738 | 79.6% |
| **3. Semántica vía LSP (`definition` + `references` + `hover`)** | Solo definición, tipos asociados y líneas de invocación | 4,575 | 1,152 | **97.8%** |

**Análisis de ahorro en mis prompts reales:**

- En el **Paso 1** pegué el bloque LSP de `classify_incident_report` (936 tokens) en **4 ocasiones** (3 sesiones de Self-Consistency + 1 prompt de refactorización): ~17,900 tokens ahorrados por uso frente a la fuerza bruta → **~71,500 tokens ahorrados**.
- En el **Paso 2** pegué el bloque LSP de `evaluate_sla_status` (1,204 tokens) en **3 ocasiones** (Chat 1 de exploración, Chat 2 para el ADR, y el prompt de refactorización): ~17,600 tokens ahorrados por uso → **~52,800 tokens ahorrados**.
- Nota: las mediciones se re-ejecutaron tras la migración a `src/domain/` y tras redactar ADR-001 (`docs/adr/*.md` entra en el alcance de la fuerza bruta: 22 → 23 archivos, 16,945 → 18,812 tokens); el nivel `grep` de `evaluate_sla_status` arrastra 6 archivos (dominio, shims, el repositorio legado y el propio auditor), mientras que el bloque LSP se mantiene pequeño porque solo extrae definición + tipos + referencias.
- Nota (H002, 2026-11-23): re-medición tras el hito de resumen de incidentes activos — el alcance de la fuerza bruta pasa de 23 → 27 archivos (18,812 → 21,791 tokens) al sumarse `src/application/ports.py`, el paquete `src/adapters/outbound/` (repositorio SQLite y factory) y la nota de aplicación de ADR-001; el nivel `grep` de `evaluate_sla_status` sube a 7 archivos al invocarlo ahora también `IncidentService.get_active_incidents_summary`. El bloque LSP sigue siendo el más económico (1,262 tokens, 94.2% de reducción).
- Nota (H003, 2026-11-24): re-medición tras el hito de ciclo de vida, duplicados y auditoría de SLA — el alcance de la fuerza bruta se mantiene en 27 archivos (sin archivos nuevos: se extienden `models.py`, `sla_calculator.py`, `services.py`, `sqlite_repository.py`, `app.py`, `schemas.py` y `cli.py`), pero el contenido crece de 90,204 → 110,651 caracteres (21,791 → 26,069 tokens). El nivel `grep` de `evaluate_sla_status` conserva 7 archivos y sube a 10,347 tokens al invocarlo ahora también `IncidentService.evaluate_incident_sla`; el de `classify_incident_report` sube a 5,986 tokens al invocarlo `IncidentService.create_incident`. Los bloques LSP siguen siendo los más económicos (1,347 tokens, 94.8%; y 1,015 tokens, 96.1%).
- Nota (H004, 2026-11-24): re-medición tras el hito de runtime en contenedores con PostgreSQL — el alcance de la fuerza bruta pasa de 27 → 29 archivos (110,651 → 127,723 caracteres; 26,069 → 30,101 tokens) al sumarse `src/adapters/outbound/postgres_repository.py` y `docs/adr/004-persistencia-postgresql-y-runtime-contenedores.md`. El nivel `grep` de `evaluate_sla_status` conserva 7 archivos y sube a 10,421 tokens (crece `services.py` con `check_health`); el de `classify_incident_report` conserva 5 archivos y sube a 6,060 tokens. Los bloques LSP siguen siendo los más económicos (1,347 tokens, 95.5%; y 1,015 tokens, 96.6%).
- Nota (H005, 2026-11-28): re-medición tras el adaptador primario MCP (ADR-005) — el alcance de la fuerza bruta pasa de 29 → 31 archivos (127,723 → 152,114 caracteres; 30,101 → 35,799 tokens) al sumarse `src/adapters/inbound/mcp_server.py` y `docs/adr/005-adaptador-mcp-sdk-oficial-stdio.md`. Los niveles `grep` y LSP no cambian: el adaptador MCP delega en `IncidentService` y no invoca directamente `evaluate_sla_status` ni `classify_incident_report`, así que los bloques LSP siguen siendo los más económicos (1,347 tokens, 96.2%; y 1,015 tokens, 97.2%).
- Nota (H006, 2026-12-01): re-medición tras el hito de duplicados semánticos (ADR-006 y ADR-007) — el alcance de la fuerza bruta pasa de 31 → 35 archivos (152,114 → 198,618 caracteres; 35,799 → 46,199 tokens) al sumarse `src/adapters/outbound/pgvector_semantic_store.py`, `src/adapters/outbound/langgraph_duplicate_detector.py`, `docs/adr/006-busqueda-semantica-pgvector.md` y `docs/adr/007-duplicados-langgraph-llm.md`. Los dos niveles `grep` crecen porque ambos símbolos viven en módulos que ahora importan `src/domain/models.py`, donde se añadieron los dos registros congelados de la búsqueda, y porque `services.py` incorpora la detección y la indexación (10,421 → 11,560 tokens sobre 7 archivos y 6,060 → 7,199 tokens sobre 5 archivos). Los bloques LSP siguen intactos y son los más económicos (1,347 tokens, 97.1%; y 1,015 tokens, 97.8%): ni el almacén vectorial ni el grafo invocan reglas del dominio.
- Nota (H007, 2026-12-01): re-medición tras la gobernanza del triaje agéntico (ADR-008) — el alcance de la fuerza bruta pasa de 35 → 36 archivos (198,618 → 206,585 caracteres; 46,199 → 48,215 tokens) al sumarse `docs/adr/008-agente-triaje-langgraph-con-fallback.md`. Los niveles `grep` y LSP no cambian en tokens absolutos porque la decisión es solo documental: sin código nuevo que invoque los símbolos auditados (11,560 tokens sobre 7 archivos y 7,199 sobre 5). Los bloques LSP siguen siendo los más económicos y sus porcentajes suben con la línea base (1,347 tokens, 97.2%; y 1,015 tokens, 97.9%).
- Nota (H007, implementación, 2026-12-01): re-medición tras implementar el triaje agéntico — el alcance de la fuerza bruta pasa de 36 → 37 archivos (206,585 → 226,175 caracteres; 48,215 → 52,509 tokens) al sumarse `src/adapters/outbound/langgraph_triage_agent.py`. El nivel `grep` de `classify_incident_report` sube de 5 → 6 archivos (7,199 → 10,738 tokens) porque el agente importa el motor de reglas del dominio como fallback; el de `evaluate_sla_status` conserva 7 archivos y sube a 11,824 tokens (crecen `services.py` y `models.py`). Los bloques LSP crecen levemente (1,436 tokens, 97.3%; y 1,152 tokens, 97.8%) porque `TriageResult` ganó dos campos aditivos.
- Nota (H008, 2026-12-10): re-medición tras la gobernanza de la evaluación sistemática de agentes (ADR-009) — el alcance de la fuerza bruta pasa de 37 → 38 archivos (226,175 → 234,713 caracteres; 52,509 → 54,735 tokens) al sumarse `docs/adr/009-plataforma-evaluacion-agentes-mlflow.md`. Los niveles `grep` y LSP no cambian en tokens absolutos porque la suite de evaluación vive en `evals/` y `tests/`, fuera del alcance del auditor (`src/**/*.py`, `data/*.json` y `docs/adr/*.md`), y no añade código que invoque los símbolos auditados (10,738 tokens sobre 6 archivos y 11,824 sobre 7). Los bloques LSP siguen siendo los más económicos (1,152 tokens, 97.9%; y 1,436 tokens, 97.4%).
- Nota (Semana 5, 2026-12-14): re-medición tras el endurecimiento de seguridad EDD (ADR-010 y ADR-011) — el alcance de la fuerza bruta pasa de 38 → 42 archivos (234,713 → 270,882 caracteres; 54,735 → 63,433 tokens) al sumarse `src/adapters/outbound/observability.py`, `src/adapters/outbound/agent_guardrails.py`, `docs/adr/010-trazabilidad-opt-in-mlflow-agentes.md` y `docs/adr/011-guardrails-seguridad-frontera-adaptadores.md`. El nivel `grep` de `classify_incident_report` conserva 6 archivos y sube a 10,808 tokens (crece el agente de triaje con la conexión de trazabilidad); el de `evaluate_sla_status` conserva 7 archivos y 11,824 tokens. Los bloques LSP no cambian (1,152 tokens, 98.2%; y 1,436 tokens, 97.7%): los guardrails y la observabilidad viven en la capa de adaptadores y no invocan los símbolos del dominio.
- Nota (H009, 2026-12-14): re-medición tras el endurecimiento de seguridad V1/V4 (ADR-012) — el
  alcance de la fuerza bruta pasa de 42 → 43 archivos (270,882 → 292,667 caracteres; 63,433 →
  68,747 tokens) al sumarse `docs/adr/012-endurecimiento-seguridad-v1-v4-en-adaptadores.md` (sin
  archivos `src/` nuevos: crecen `agent_guardrails.py` y `langgraph_triage_agent.py` con el piso
  de seguridad y el saneamiento del prompt, y `sqlite_repository.py`/`postgres_repository.py`/
  `pgvector_semantic_store.py` con el SQL estático de la remediación S608). El nivel `grep` de
  `classify_incident_report` conserva 6 archivos y sube a 11,994 tokens (el agente endurecido
  importa los guardrails y crece su nodo de razonamiento); el de `evaluate_sla_status` conserva
  7 archivos y sube levemente a 11,826 tokens. Los bloques LSP siguen siendo los más económicos
  y no cambian (1,152 tokens, 98.3%; y 1,436 tokens, 97.9%): el endurecimiento vive en
  adaptadores y no invoca los símbolos del dominio.

### 4.2 Comparación de Formatos de Serialización (`--compare-formats`)
Registra los tokens medidos con `tiktoken` para los 10 incidentes en JSON indentado, JSON compacto, YAML y CSV, y explica qué formato elegirías al inyectar datos tabulares o logs largos en la ventana de contexto.

| Formato de Serialización | Caracteres | Tokens (`tiktoken o200k_base`) |
| :--- | :---: | :---: |
| JSON Indentado (indent=2) | 2,942 | 878 |
| JSON Compacto (minified) | 2,641 | 728 |
| YAML Equivalente | 2,579 | 755 |
| CSV Delimitado por `\|` | 2,171 | **617** |

**Elección de formato:** el CSV es ~30% más económico que el JSON indentado (617 vs 878 tokens). Para inyectar datos tabulares planos (logs, listados de incidentes) elegiría **CSV o JSON compacto**; el JSON indentado desperdicia ~17% de tokens solo en formato. Sin embargo, si los datos tienen anidamiento o textos libres que podrían contener delimitadores ambiguos (el `raw_text` de un incidente podría contener `|` o comas), el **JSON compacto** es más seguro estructuralmente. En mis prompts usé JSON indentado por legibilidad — aceptable para 10 registros, pero escala mal con volúmenes mayores.
