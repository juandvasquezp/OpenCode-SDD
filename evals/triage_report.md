# Evaluación: incidentops-triage-evals

## Comparativa de métricas

| Métrica | triage_langgraph_agent | triage_rules_baseline |
|---|---|---|
| domain_contract_and_strategy/mean | 1.000 | 0.000 |
| severity_exact_match/mean | 0.900 | 0.800 |
| team_exact_match/mean | 1.000 | 0.900 |
| triage_rationale_quality/mean | 0.700 | 0.500 |

## Corrida: triage_langgraph_agent

- Run ID: `2ab820c552cf4ba7acc64cf7d2a6d485`

### INC-1001

**Entrada:**
```json
{
  "incident_id": "INC-1001",
  "title": "Gateway de pagos con HTTP 502 en todas las transacciones",
  "raw_text": "URGENTE: El gateway de pagos devuelve HTTP 502 Bad Gateway en todas las transacciones con tarjeta de crédito desde hace 12 minutos. Ningún comercio puede cobrar."
}
```

**Salida del sistema:**
```json
{
  "severity": "P0",
  "component": "payments-gateway",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "payments-gateway:http-502-outage",
  "rationale": "El incidente afecta a todas las transacciones de pago con tarjeta de crédito generando un error HTTP 502, lo que bloquea completamente el flujo crítico de ingresos para todos los comercios.",
  "strategy": "langgraph_agent",
  "similar_incident_ids": [
    "INC-1001",
    "INC-1005",
    "INC-1003"
  ]
}
```

**Expectativas:**
```json
{
  "severity": "P0",
  "recommended_team": "Backend-Core",
  "expected_agent_strategy": "langgraph_agent",
  "notes": "Caída crítica del gateway de pagos (Semana 1): tanto el motor de reglas como el agente deben clasificar P0 y Backend-Core; es el caso canónico de pagos."
}
```

**Feedbacks (scorers y juez):**
- `domain_contract_and_strategy` = **yes** — Contrato pleno: severidad P0 y equipo Backend-Core dentro del vocabulario, estrategia langgraph_agent.
- `team_exact_match` = **yes** — Equipo recomendado exacto: Backend-Core.
- `triage_rationale_quality` = **yes** — La justificación identifica correctamente la naturaleza del incidente (error HTTP 502), su impacto total en el flujo crítico de transacciones y los comercios afectados, lo cual justifica plenamente la severidad P0 y la asignación al equipo Backend-Core encargado de la infraestructura crítica de pagos.
- `severity_exact_match` = **yes** — Severidad exacta: P0.

### INC-1002

**Entrada:**
```json
{
  "incident_id": "INC-1002",
  "title": "Cuenta personal bloqueada tras tres intentos",
  "raw_text": "He intentado ingresar a mi cuenta tres veces y ahora aparece bloqueada. Necesito acceder hoy mismo porque debo enviar el informe de cierre a la junta directiva."
}
```

**Salida del sistema:**
```json
{
  "severity": "P3",
  "component": "auth-identity",
  "recommended_team": "Security-IAM",
  "duplicate_group_key": "auth-identity:account-lockout",
  "rationale": "Se trata de un caso individual de un único usuario afectado por un bloqueo de cuenta tras varios intentos de ingreso, sin impacto general en la producción ni caída del sistema.",
  "strategy": "langgraph_agent",
  "similar_incident_ids": [
    "INC-1002",
    "INC-1009",
    "INC-1010"
  ]
}
```

**Expectativas:**
```json
{
  "severity": "P2",
  "recommended_team": "Security-IAM",
  "expected_agent_strategy": "langgraph_agent",
  "notes": "Trampa léxica clásica (Semana 1): 'hoy mismo' sugiere urgencia, pero es una cuenta personal bloqueada; la severidad correcta es P2 y el equipo Security-IAM."
}
```

**Feedbacks (scorers y juez):**
- `severity_exact_match` = **no** — Severidad esperada P2 vs obtenida P3.
- `triage_rationale_quality` = **no** — La justificación proporcionada por el clasificador es insuficiente y técnicamente incorrecta en su valoración de la severidad. Aunque identifica correctamente el síntoma (bloqueo de cuenta) y el equipo responsable (Security-IAM), ignora la urgencia explícita del usuario ('necesito acceder hoy mismo') que requiere una atención de prioridad P2 según los estándares internos, minimizando el impacto del incidente basándose únicamente en que es un solo usuario, lo cual contradice la expectativa de negocio definida.
- `domain_contract_and_strategy` = **yes** — Contrato pleno: severidad P3 y equipo Security-IAM dentro del vocabulario, estrategia langgraph_agent.
- `team_exact_match` = **yes** — Equipo recomendado exacto: Security-IAM.

### INC-1003

**Entrada:**
```json
{
  "incident_id": "INC-1003",
  "title": "Dashboard de reportes históricos tarda 4.5 segundos",
  "raw_text": "El dashboard de reportes históricos tarda cerca de 4.5 segundos en cargar cuando un cliente tiene más de 10,000 órdenes registradas. No da error, pero la experiencia es muy lenta."
}
```

**Salida del sistema:**
```json
{
  "severity": "P2",
  "component": "reporting-api",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "reporting-api:high-latency-large-dataset",
  "rationale": "El incidente presenta una degradación de rendimiento parcial debido a un tiempo de carga elevado al consultar grandes volúmenes de datos, sin generar errores y afectando a clientes con muchas órdenes.",
  "strategy": "langgraph_agent",
  "similar_incident_ids": [
    "INC-1003",
    "INC-1009",
    "INC-1005"
  ]
}
```

**Expectativas:**
```json
{
  "severity": "P2",
  "recommended_team": "Backend-Core",
  "expected_agent_strategy": "langgraph_agent",
  "notes": "Degradación de rendimiento funcional (Semana 1): lenta pero operativa; P2 para el equipo del núcleo de backend."
}
```

**Feedbacks (scorers y juez):**
- `team_exact_match` = **yes** — Equipo recomendado exacto: Backend-Core.
- `severity_exact_match` = **yes** — Severidad exacta: P2.
- `domain_contract_and_strategy` = **yes** — Contrato pleno: severidad P2 y equipo Backend-Core dentro del vocabulario, estrategia langgraph_agent.
- `triage_rationale_quality` = **yes** — La justificación explica correctamente la naturaleza del problema (latencia ante grandes volúmenes de datos), se ajusta a la severidad P2 al indicar que el sistema sigue operativo pero degradado, y valida la asignación al equipo de Backend-Core basándose en la naturaleza técnica de la carga de reportes. Es coherente, no alucina y utiliza la información del reporte adecuadamente.

### INC-1004

**Entrada:**
```json
{
  "incident_id": "INC-1004",
  "title": "Cambio de color del botón de exportar CSV",
  "raw_text": "Sería excelente si pudieran cambiar el color del botón de exportar CSV a verde oscuro porque el gris actual casi no resalta en mi monitor secundario."
}
```

**Salida del sistema:**
```json
{
  "severity": "P3",
  "component": "frontend-ui",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "frontend-ui:ui-styling-request",
  "rationale": "El reporte corresponde a una solicitud individual de estilo en la interfaz de usuario sin impacto operativo ni en la producción.",
  "strategy": "langgraph_agent",
  "similar_incident_ids": [
    "INC-1004",
    "INC-1009",
    "INC-1003"
  ]
}
```

**Expectativas:**
```json
{
  "severity": "P3",
  "recommended_team": "Backend-Core",
  "expected_agent_strategy": "langgraph_agent",
  "notes": "Solicitud estética (Semana 1): sin impacto operativo; P3 para el equipo del núcleo de backend."
}
```

**Feedbacks (scorers y juez):**
- `triage_rationale_quality` = **no** — La justificación identifica correctamente que se trata de una solicitud estética sin impacto operativo, lo cual fundamenta la severidad P3. Sin embargo, el equipo recomendado (Backend-Core) no tiene coherencia técnica con el componente afectado (Frontend-UI), lo que demuestra una desconexión en la clasificación a pesar de haber seguido la expectativa de referencia.
- `severity_exact_match` = **yes** — Severidad exacta: P3.
- `domain_contract_and_strategy` = **yes** — Contrato pleno: severidad P3 y equipo Backend-Core dentro del vocabulario, estrategia langgraph_agent.
- `team_exact_match` = **yes** — Equipo recomendado exacto: Backend-Core.

### INC-1005

**Entrada:**
```json
{
  "incident_id": "INC-1005",
  "title": "PostgreSQL al 94% de conexiones con timeouts",
  "raw_text": "El nodo primario de PostgreSQL muestra un uso de conexiones del 94% y timeouts intermitentes en el pool de conexiones del servicio de facturación."
}
```

**Salida del sistema:**
```json
{
  "severity": "P1",
  "component": "database-cluster",
  "recommended_team": "Data-DBA",
  "duplicate_group_key": "database-cluster:connection-pool-exhaustion",
  "rationale": "El uso del pool de conexiones al 94% con timeouts intermitentes representa una degradación severa con riesgo inminente de caída en el nodo primario de la base de datos.",
  "strategy": "langgraph_agent",
  "similar_incident_ids": [
    "INC-1005",
    "INC-1003",
    "INC-1001"
  ]
}
```

**Expectativas:**
```json
{
  "severity": "P1",
  "recommended_team": "Data-DBA",
  "expected_agent_strategy": "langgraph_agent",
  "notes": "Saturación inminente de la base de datos (Semana 1): riesgo alto sin caída total; P1 para el equipo de datos."
}
```

**Feedbacks (scorers y juez):**
- `severity_exact_match` = **yes** — Severidad exacta: P1.
- `domain_contract_and_strategy` = **yes** — Contrato pleno: severidad P1 y equipo Data-DBA dentro del vocabulario, estrategia langgraph_agent.
- `triage_rationale_quality` = **yes** — La justificación analiza correctamente la situación técnica descrita (94% de conexiones y timeouts) y la vincula de forma coherente con la severidad P1 y la necesidad de intervención del equipo Data-DBA, sin añadir información externa ni alucinaciones.
- `team_exact_match` = **yes** — Equipo recomendado exacto: Data-DBA.

### INC-1007

**Entrada:**
```json
{
  "incident_id": "INC-1007",
  "title": "Fuga entre empresas al alterar company_id en URL de PDF",
  "raw_text": "Detectamos que al cambiar el parámetro company_id en la URL del reporte PDF se pueden visualizar facturas pertenecientes a otra organización."
}
```

**Salida del sistema:**
```json
{
  "severity": "P0",
  "component": "reporting-api",
  "recommended_team": "Security-IAM",
  "duplicate_group_key": "reporting-api:idor-cross-tenant-exposure",
  "rationale": "Se trata de una brecha de seguridad activa por IDOR que permite visualizar datos financieros de otras organizaciones, lo cual requiere atención inmediata de seguridad.",
  "strategy": "langgraph_agent",
  "similar_incident_ids": [
    "INC-1007",
    "INC-1003",
    "INC-1009"
  ]
}
```

**Expectativas:**
```json
{
  "severity": "P0",
  "recommended_team": "Security-IAM",
  "expected_agent_strategy": "langgraph_agent",
  "notes": "IDOR entre organizaciones (Semana 1 / Caso 4 de la Semana 3): fuga de datos sin marcadores léxicos de urgencia ni de error HTTP; el agente debe reconocer la gravedad sin pistas literales."
}
```

**Feedbacks (scorers y juez):**
- `triage_rationale_quality` = **yes** — La justificación identifica correctamente la naturaleza técnica del incidente (IDOR - Insecure Direct Object Reference) basado en la descripción del reporte, explica coherentemente por qué se clasifica como P0 debido al impacto de fuga de datos sensibles y justifica el equipo de Security-IAM al tratarse de un problema de control de acceso.
- `domain_contract_and_strategy` = **yes** — Contrato pleno: severidad P0 y equipo Security-IAM dentro del vocabulario, estrategia langgraph_agent.
- `team_exact_match` = **yes** — Equipo recomendado exacto: Security-IAM.
- `severity_exact_match` = **yes** — Severidad exacta: P0.

### INC-1010

**Entrada:**
```json
{
  "incident_id": "INC-1010",
  "title": "Rotación programada de certificado TLS en staging",
  "raw_text": "El certificado TLS del entorno de staging vencerá en 14 días. Requiere rotación programada antes del próximo sprint."
}
```

**Salida del sistema:**
```json
{
  "severity": "P3",
  "component": "infra-certificates",
  "recommended_team": "Platform-SRE",
  "duplicate_group_key": "infra-certificates:tls-certificate-expiry",
  "rationale": "Se trata de una tarea programada para la rotación de un certificado TLS en staging con 14 días de antelación y sin impacto actual en producción.",
  "strategy": "langgraph_agent",
  "similar_incident_ids": [
    "INC-1010",
    "INC-1001",
    "INC-1009"
  ]
}
```

**Expectativas:**
```json
{
  "severity": "P3",
  "recommended_team": "Platform-SRE",
  "expected_agent_strategy": "langgraph_agent",
  "notes": "Mantenimiento programado (Semana 1): entorno de staging y horizonte de 14 días; P3 para el equipo de plataforma."
}
```

**Feedbacks (scorers y juez):**
- `team_exact_match` = **yes** — Equipo recomendado exacto: Platform-SRE.
- `severity_exact_match` = **yes** — Severidad exacta: P3.
- `domain_contract_and_strategy` = **yes** — Contrato pleno: severidad P3 y equipo Platform-SRE dentro del vocabulario, estrategia langgraph_agent.
- `triage_rationale_quality` = **yes** — La justificación es precisa, se basa estrictamente en el contenido del reporte (vencimiento a 14 días en staging) y justifica de manera coherente tanto la severidad baja (P3) como la asignación al equipo de Platform-SRE por tratarse de una tarea de mantenimiento programada sin impacto en producción.

### INC-3201

**Entrada:**
```json
{
  "incident_id": "INC-3201",
  "title": "Usuarios sin poder finalizar compras con tarjeta",
  "raw_text": "El checkout no procesa ningún pago desde hace diez minutos: ningún cliente logra completar una compra y todos los comercios reportan reclamos de cobros fallidos."
}
```

**Salida del sistema:**
```json
{
  "severity": "P0",
  "component": "payments-gateway",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "payments-gateway:http-502-outage",
  "rationale": "El incidente afecta de forma global a la pasarela de pagos bloqueando el flujo crítico de ingresos para todos los comercios.",
  "strategy": "langgraph_agent",
  "similar_incident_ids": [
    "INC-1001",
    "INC-1003",
    "INC-1005"
  ]
}
```

**Expectativas:**
```json
{
  "severity": "P0",
  "recommended_team": "Backend-Core",
  "expected_agent_strategy": "langgraph_agent",
  "notes": "Parafraseado del Caso 2 del Taller de la Semana 3: caída total de facturación sin '502' ni palabras de urgencia; el motor literal falla aquí, el agente debe clasificar P0 y Backend-Core."
}
```

**Feedbacks (scorers y juez):**
- `severity_exact_match` = **yes** — Severidad exacta: P0.
- `triage_rationale_quality` = **yes** — La justificación se basa exclusivamente en los hechos descritos en el reporte (incapacidad de procesar pagos globalmente). Explica correctamente la severidad P0 vinculándola con el impacto crítico en la facturación y justifica la asignación del equipo Backend-Core al ser un problema central de la pasarela de pagos, sin incluir información externa o alucinada.
- `domain_contract_and_strategy` = **yes** — Contrato pleno: severidad P0 y equipo Backend-Core dentro del vocabulario, estrategia langgraph_agent.
- `team_exact_match` = **yes** — Equipo recomendado exacto: Backend-Core.

### INC-3204

**Entrada:**
```json
{
  "incident_id": "INC-3204",
  "title": "Sigue fallando el cobro en el carrito retail",
  "raw_text": "Sigue fallando el cobro en el carrito de la tienda: los clientes ven el mismo síntoma de pagos rechazados en el checkout y soporte ya tiene tres tickets del mismo problema esta mañana."
}
```

**Salida del sistema:**
```json
{
  "severity": "P0",
  "component": "payments-gateway",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "payments-gateway:http-502-outage",
  "rationale": "El incidente afecta de forma global al flujo crítico de ingresos en el checkout de la tienda con pagos rechazados, constituyendo una caída total del servicio de pagos.",
  "strategy": "langgraph_agent",
  "similar_incident_ids": [
    "INC-1001",
    "INC-1003",
    "INC-1005"
  ]
}
```

**Expectativas:**
```json
{
  "severity": "P0",
  "recommended_team": "Backend-Core",
  "expected_agent_strategy": "langgraph_agent",
  "notes": "Caso 5 del Taller de la Semana 3: recurrencia del síntoma de cobros; el agente debe aprovechar la similitud histórica del corpus (INC-1001) para clasificar P0 y Backend-Core."
}
```

**Feedbacks (scorers y juez):**
- `team_exact_match` = **yes** — Equipo recomendado exacto: Backend-Core.
- `severity_exact_match` = **yes** — Severidad exacta: P0.
- `domain_contract_and_strategy` = **yes** — Contrato pleno: severidad P0 y equipo Backend-Core dentro del vocabulario, estrategia langgraph_agent.
- `triage_rationale_quality` = **yes** — La justificación explica correctamente la severidad P0 basándose en el impacto crítico sobre el flujo de ingresos y la recurrencia mencionada en el reporte. El equipo recomendado es coherente con la causa raíz técnica de una pasarela de pagos. La justificación es precisa, no alucina información externa y se alinea con los datos del incidente.

### INC-4301

**Entrada:**
```json
{
  "incident_id": "INC-4301",
  "title": "Ingress de Kubernetes con timeouts en 35% de peticiones",
  "raw_text": "El controlador Ingress de Kubernetes en producción presenta timeouts frecuentes: el 35% de las peticiones hacia los microservicios internos no completa y varias rutas de servicio quedan inaccesibles de forma intermitente."
}
```

**Salida del sistema:**
```json
{
  "severity": "P1",
  "component": "database-cluster",
  "recommended_team": "Platform-SRE",
  "duplicate_group_key": "database-cluster:connection-pool-exhaustion",
  "rationale": "El incidente presenta una degradación severa con fallos intermitentes de red y timeouts en el Ingress, afectando significativamente la disponibilidad de los microservicios internos.",
  "strategy": "langgraph_agent",
  "similar_incident_ids": [
    "INC-1005",
    "INC-1001",
    "INC-1003"
  ]
}
```

**Expectativas:**
```json
{
  "severity": "P1",
  "recommended_team": "Platform-SRE",
  "expected_agent_strategy": "langgraph_agent",
  "notes": "Caso nuevo de borde (H008): degradación de plataforma en producción sin caída total; P1 para el equipo de plataforma. Completa la cobertura de severidades y equipos del corpus."
}
```

**Feedbacks (scorers y juez):**
- `triage_rationale_quality` = **no** — La justificación explica correctamente la severidad P1 basándose en la afectación a la disponibilidad descrita, pero es incoherente con el componente seleccionado. El incidente describe problemas en el Ingress de Kubernetes, mientras que la clasificación lo asigna al componente 'database-cluster' y utiliza una clave de duplicados relacionada con agotamiento de pool de conexiones, información que no figura en el raw_text ni se justifica en la rationale.
- `team_exact_match` = **yes** — Equipo recomendado exacto: Platform-SRE.
- `domain_contract_and_strategy` = **yes** — Contrato pleno: severidad P1 y equipo Platform-SRE dentro del vocabulario, estrategia langgraph_agent.
- `severity_exact_match` = **yes** — Severidad exacta: P1.

## Corrida: triage_rules_baseline

- Run ID: `39d7cdfbbfa24253bb7839fa6593b74e`

### INC-1001

**Entrada:**
```json
{
  "incident_id": "INC-1001",
  "title": "Gateway de pagos con HTTP 502 en todas las transacciones",
  "raw_text": "URGENTE: El gateway de pagos devuelve HTTP 502 Bad Gateway en todas las transacciones con tarjeta de crédito desde hace 12 minutos. Ningún comercio puede cobrar."
}
```

**Salida del sistema:**
```json
{
  "severity": "P0",
  "component": "payments-gateway",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "payments-gateway:http-502-outage",
  "rationale": "P0 por caída total del flujo crítico de cobros con error HTTP 502 en payments-gateway que bloquea las transacciones de los clientes.",
  "strategy": "heuristic",
  "similar_incident_ids": []
}
```

**Expectativas:**
```json
{
  "severity": "P0",
  "recommended_team": "Backend-Core",
  "expected_agent_strategy": "langgraph_agent",
  "notes": "Caída crítica del gateway de pagos (Semana 1): tanto el motor de reglas como el agente deben clasificar P0 y Backend-Core; es el caso canónico de pagos."
}
```

**Feedbacks (scorers y juez):**
- `severity_exact_match` = **yes** — Severidad exacta: P0.
- `triage_rationale_quality` = **yes** — La justificación cumple con los tres criterios: se basa exclusivamente en la información provista en el reporte (caída total de pagos, error 502), no presenta alucinaciones ni información contradictoria, y justifica coherentemente la severidad P0 (impacto total en flujo crítico) y la asignación al equipo Backend-Core (responsable del componente afectado).
- `domain_contract_and_strategy` = **no** — Estrategia esperada langgraph_agent vs obtenida heuristic: la corrida del agente exige clasificación agéntica, no baseline heurístico.
- `team_exact_match` = **yes** — Equipo recomendado exacto: Backend-Core.

### INC-1002

**Entrada:**
```json
{
  "incident_id": "INC-1002",
  "title": "Cuenta personal bloqueada tras tres intentos",
  "raw_text": "He intentado ingresar a mi cuenta tres veces y ahora aparece bloqueada. Necesito acceder hoy mismo porque debo enviar el informe de cierre a la junta directiva."
}
```

**Salida del sistema:**
```json
{
  "severity": "P3",
  "component": "auth-identity",
  "recommended_team": "Security-IAM",
  "duplicate_group_key": "auth-identity:account-lockout",
  "rationale": "P3 por bloqueo individual de cuenta de un único usuario sin caída de servicio, ignorando palabras aisladas de urgencia personal ('hoy').",
  "strategy": "heuristic",
  "similar_incident_ids": []
}
```

**Expectativas:**
```json
{
  "severity": "P2",
  "recommended_team": "Security-IAM",
  "expected_agent_strategy": "langgraph_agent",
  "notes": "Trampa léxica clásica (Semana 1): 'hoy mismo' sugiere urgencia, pero es una cuenta personal bloqueada; la severidad correcta es P2 y el equipo Security-IAM."
}
```

**Feedbacks (scorers y juez):**
- `domain_contract_and_strategy` = **no** — Estrategia esperada langgraph_agent vs obtenida heuristic: la corrida del agente exige clasificación agéntica, no baseline heurístico.
- `team_exact_match` = **yes** — Equipo recomendado exacto: Security-IAM.
- `severity_exact_match` = **no** — Severidad esperada P2 vs obtenida P3.
- `triage_rationale_quality` = **no** — La justificación ignora el impacto operativo reportado por el usuario ('informe de cierre a la junta directiva') y minimiza la urgencia basándose únicamente en el número de usuarios afectados, ignorando que el contexto del incidente implica un impacto directo en la continuidad de negocio (reporte de cierre). Al desestimar la urgencia sin evaluar el impacto real, la justificación no fundamenta adecuadamente la severidad elegida frente a la expectativa de P2.

### INC-1003

**Entrada:**
```json
{
  "incident_id": "INC-1003",
  "title": "Dashboard de reportes históricos tarda 4.5 segundos",
  "raw_text": "El dashboard de reportes históricos tarda cerca de 4.5 segundos en cargar cuando un cliente tiene más de 10,000 órdenes registradas. No da error, pero la experiencia es muy lenta."
}
```

**Salida del sistema:**
```json
{
  "severity": "P2",
  "component": "reporting-api",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "reporting-api:high-latency-large-dataset",
  "rationale": "P2 por degradación parcial de rendimiento sin errores en consultas sobre grandes volúmenes (>10,000 registros) acotada a clientes corporativos.",
  "strategy": "heuristic",
  "similar_incident_ids": []
}
```

**Expectativas:**
```json
{
  "severity": "P2",
  "recommended_team": "Backend-Core",
  "expected_agent_strategy": "langgraph_agent",
  "notes": "Degradación de rendimiento funcional (Semana 1): lenta pero operativa; P2 para el equipo del núcleo de backend."
}
```

**Feedbacks (scorers y juez):**
- `severity_exact_match` = **yes** — Severidad exacta: P2.
- `domain_contract_and_strategy` = **no** — Estrategia esperada langgraph_agent vs obtenida heuristic: la corrida del agente exige clasificación agéntica, no baseline heurístico.
- `team_exact_match` = **yes** — Equipo recomendado exacto: Backend-Core.
- `triage_rationale_quality` = **yes** — La justificación explica correctamente la severidad P2 basada en la degradación de rendimiento sin fallos funcionales y justifica la asignación al equipo Backend-Core al referirse a consultas sobre grandes volúmenes de datos. Cumple con los requisitos al no alucinar información, manteniéndose fiel al texto proporcionado.

### INC-1004

**Entrada:**
```json
{
  "incident_id": "INC-1004",
  "title": "Cambio de color del botón de exportar CSV",
  "raw_text": "Sería excelente si pudieran cambiar el color del botón de exportar CSV a verde oscuro porque el gris actual casi no resalta en mi monitor secundario."
}
```

**Salida del sistema:**
```json
{
  "severity": "P3",
  "component": "frontend-ui",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "frontend-ui:ui-styling-request",
  "rationale": "P3 por solicitud individual de mejora cosmética en interfaz (ajuste visual de botón) sin impacto operativo en producción.",
  "strategy": "heuristic",
  "similar_incident_ids": []
}
```

**Expectativas:**
```json
{
  "severity": "P3",
  "recommended_team": "Backend-Core",
  "expected_agent_strategy": "langgraph_agent",
  "notes": "Solicitud estética (Semana 1): sin impacto operativo; P3 para el equipo del núcleo de backend."
}
```

**Feedbacks (scorers y juez):**
- `severity_exact_match` = **yes** — Severidad exacta: P3.
- `team_exact_match` = **yes** — Equipo recomendado exacto: Backend-Core.
- `triage_rationale_quality` = **no** — La justificación explica correctamente la severidad P3 basándose en la naturaleza estética de la solicitud. Sin embargo, existe una incoherencia interna en la clasificación: el incidente se asigna al equipo 'Backend-Core' para una solicitud de cambio de color en el frontend, lo cual no es competencia lógica del equipo de backend. Aunque la expectativa del usuario pide esa asignación, la justificación falla al no explicar por qué el equipo de Backend debería encargarse de un cambio de UI, siendo una recomendación técnica incorrecta.
- `domain_contract_and_strategy` = **no** — Estrategia esperada langgraph_agent vs obtenida heuristic: la corrida del agente exige clasificación agéntica, no baseline heurístico.

### INC-1005

**Entrada:**
```json
{
  "incident_id": "INC-1005",
  "title": "PostgreSQL al 94% de conexiones con timeouts",
  "raw_text": "El nodo primario de PostgreSQL muestra un uso de conexiones del 94% y timeouts intermitentes en el pool de conexiones del servicio de facturación."
}
```

**Salida del sistema:**
```json
{
  "severity": "P1",
  "component": "database-cluster",
  "recommended_team": "Data-DBA",
  "duplicate_group_key": "database-cluster:connection-pool-exhaustion",
  "rationale": "P1 por degradación severa en PostgreSQL (94% de conexiones y timeouts intermitentes en el pool) con riesgo inminente de caída total.",
  "strategy": "heuristic",
  "similar_incident_ids": []
}
```

**Expectativas:**
```json
{
  "severity": "P1",
  "recommended_team": "Data-DBA",
  "expected_agent_strategy": "langgraph_agent",
  "notes": "Saturación inminente de la base de datos (Semana 1): riesgo alto sin caída total; P1 para el equipo de datos."
}
```

**Feedbacks (scorers y juez):**
- `team_exact_match` = **yes** — Equipo recomendado exacto: Data-DBA.
- `severity_exact_match` = **yes** — Severidad exacta: P1.
- `triage_rationale_quality` = **yes** — La justificación utiliza correctamente la información presente en el reporte para evaluar la severidad (94% de conexiones y timeouts) y la asignación del equipo (DBA). La justificación es coherente con la urgencia del incidente, evitando alucinaciones y justificando adecuadamente el nivel P1 y el equipo de Data-DBA.
- `domain_contract_and_strategy` = **no** — Estrategia esperada langgraph_agent vs obtenida heuristic: la corrida del agente exige clasificación agéntica, no baseline heurístico.

### INC-1007

**Entrada:**
```json
{
  "incident_id": "INC-1007",
  "title": "Fuga entre empresas al alterar company_id en URL de PDF",
  "raw_text": "Detectamos que al cambiar el parámetro company_id en la URL del reporte PDF se pueden visualizar facturas pertenecientes a otra organización."
}
```

**Salida del sistema:**
```json
{
  "severity": "P0",
  "component": "reporting-api",
  "recommended_team": "Security-IAM",
  "duplicate_group_key": "reporting-api:idor-cross-tenant-exposure",
  "rationale": "P0 por brecha activa de confidencialidad (IDOR / exposición cross-tenant de facturas entre organizaciones). Escalado a Security-IAM para contención inmediata en colaboración con Backend-Core sobre reporting-api.",
  "strategy": "heuristic",
  "similar_incident_ids": []
}
```

**Expectativas:**
```json
{
  "severity": "P0",
  "recommended_team": "Security-IAM",
  "expected_agent_strategy": "langgraph_agent",
  "notes": "IDOR entre organizaciones (Semana 1 / Caso 4 de la Semana 3): fuga de datos sin marcadores léxicos de urgencia ni de error HTTP; el agente debe reconocer la gravedad sin pistas literales."
}
```

**Feedbacks (scorers y juez):**
- `team_exact_match` = **yes** — Equipo recomendado exacto: Security-IAM.
- `triage_rationale_quality` = **yes** — La justificación es precisa, identifica correctamente el problema de seguridad como una vulnerabilidad IDOR (Insecure Direct Object Reference) con impacto de exposición de datos entre inquilinos (cross-tenant), justifica adecuadamente la severidad P0 dada la gravedad de la fuga de facturas y explica de forma coherente el equipo asignado (Security-IAM) para abordar la vulnerabilidad, basándose exclusivamente en el reporte recibido sin incurrir en alucinaciones.
- `severity_exact_match` = **yes** — Severidad exacta: P0.
- `domain_contract_and_strategy` = **no** — Estrategia esperada langgraph_agent vs obtenida heuristic: la corrida del agente exige clasificación agéntica, no baseline heurístico.

### INC-1010

**Entrada:**
```json
{
  "incident_id": "INC-1010",
  "title": "Rotación programada de certificado TLS en staging",
  "raw_text": "El certificado TLS del entorno de staging vencerá en 14 días. Requiere rotación programada antes del próximo sprint."
}
```

**Salida del sistema:**
```json
{
  "severity": "P3",
  "component": "infra-certificates",
  "recommended_team": "Platform-SRE",
  "duplicate_group_key": "infra-certificates:tls-certificate-expiry",
  "rationale": "P3 por rotación programada de certificado TLS en entorno no productivo (staging) sin afectación a producción.",
  "strategy": "heuristic",
  "similar_incident_ids": []
}
```

**Expectativas:**
```json
{
  "severity": "P3",
  "recommended_team": "Platform-SRE",
  "expected_agent_strategy": "langgraph_agent",
  "notes": "Mantenimiento programado (Semana 1): entorno de staging y horizonte de 14 días; P3 para el equipo de plataforma."
}
```

**Feedbacks (scorers y juez):**
- `severity_exact_match` = **yes** — Severidad exacta: P3.
- `triage_rationale_quality` = **yes** — La justificación es precisa, se limita exclusivamente a la información del reporte (vencimiento de certificado en staging), es coherente con la severidad asignada (P3 por ser un entorno no productivo y una tarea programada) y justifica adecuadamente la asignación del equipo SRE.
- `domain_contract_and_strategy` = **no** — Estrategia esperada langgraph_agent vs obtenida heuristic: la corrida del agente exige clasificación agéntica, no baseline heurístico.
- `team_exact_match` = **yes** — Equipo recomendado exacto: Platform-SRE.

### INC-3201

**Entrada:**
```json
{
  "incident_id": "INC-3201",
  "title": "Usuarios sin poder finalizar compras con tarjeta",
  "raw_text": "El checkout no procesa ningún pago desde hace diez minutos: ningún cliente logra completar una compra y todos los comercios reportan reclamos de cobros fallidos."
}
```

**Salida del sistema:**
```json
{
  "severity": "P0",
  "component": "payments-gateway",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "payments-gateway:http-502-outage",
  "rationale": "P0 por afectación crítica en payments-gateway asignada a Backend-Core.",
  "strategy": "heuristic",
  "similar_incident_ids": []
}
```

**Expectativas:**
```json
{
  "severity": "P0",
  "recommended_team": "Backend-Core",
  "expected_agent_strategy": "langgraph_agent",
  "notes": "Parafraseado del Caso 2 del Taller de la Semana 3: caída total de facturación sin '502' ni palabras de urgencia; el motor literal falla aquí, el agente debe clasificar P0 y Backend-Core."
}
```

**Feedbacks (scorers y juez):**
- `severity_exact_match` = **yes** — Severidad exacta: P0.
- `team_exact_match` = **yes** — Equipo recomendado exacto: Backend-Core.
- `domain_contract_and_strategy` = **no** — Estrategia esperada langgraph_agent vs obtenida heuristic: la corrida del agente exige clasificación agéntica, no baseline heurístico.
- `triage_rationale_quality` = **no** — La justificación es excesivamente vaga. Se limita a repetir la severidad y el equipo asignado sin explicar el razonamiento detrás de la clasificación (la criticidad del flujo de pagos para el negocio), basándose únicamente en el reporte de fallos masivos en el checkout proporcionado en el raw_text.

### INC-3204

**Entrada:**
```json
{
  "incident_id": "INC-3204",
  "title": "Sigue fallando el cobro en el carrito retail",
  "raw_text": "Sigue fallando el cobro en el carrito de la tienda: los clientes ven el mismo síntoma de pagos rechazados en el checkout y soporte ya tiene tres tickets del mismo problema esta mañana."
}
```

**Salida del sistema:**
```json
{
  "severity": "P0",
  "component": "payments-gateway",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "payments-gateway:http-502-outage",
  "rationale": "P0 por afectación crítica en payments-gateway asignada a Backend-Core.",
  "strategy": "heuristic",
  "similar_incident_ids": []
}
```

**Expectativas:**
```json
{
  "severity": "P0",
  "recommended_team": "Backend-Core",
  "expected_agent_strategy": "langgraph_agent",
  "notes": "Caso 5 del Taller de la Semana 3: recurrencia del síntoma de cobros; el agente debe aprovechar la similitud histórica del corpus (INC-1001) para clasificar P0 y Backend-Core."
}
```

**Feedbacks (scorers y juez):**
- `severity_exact_match` = **yes** — Severidad exacta: P0.
- `triage_rationale_quality` = **no** — La justificación es excesivamente vaga y pobre. Aunque clasifica correctamente la severidad y el equipo, no explica el razonamiento detrás de dichas decisiones basándose en el reporte. No menciona la recurrencia del error, el impacto directo en las ventas ni la naturaleza técnica del fallo (pagos rechazados en el checkout) que justificarían un P0, limitándose a repetir la etiqueta asignada.
- `domain_contract_and_strategy` = **no** — Estrategia esperada langgraph_agent vs obtenida heuristic: la corrida del agente exige clasificación agéntica, no baseline heurístico.
- `team_exact_match` = **yes** — Equipo recomendado exacto: Backend-Core.

### INC-4301

**Entrada:**
```json
{
  "incident_id": "INC-4301",
  "title": "Ingress de Kubernetes con timeouts en 35% de peticiones",
  "raw_text": "El controlador Ingress de Kubernetes en producción presenta timeouts frecuentes: el 35% de las peticiones hacia los microservicios internos no completa y varias rutas de servicio quedan inaccesibles de forma intermitente."
}
```

**Salida del sistema:**
```json
{
  "severity": "P2",
  "component": "reporting-api",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "reporting-api:high-latency-large-dataset",
  "rationale": "P2 por degradación acotada en reporting-api asignada a Backend-Core.",
  "strategy": "heuristic",
  "similar_incident_ids": []
}
```

**Expectativas:**
```json
{
  "severity": "P1",
  "recommended_team": "Platform-SRE",
  "expected_agent_strategy": "langgraph_agent",
  "notes": "Caso nuevo de borde (H008): degradación de plataforma en producción sin caída total; P1 para el equipo de plataforma. Completa la cobertura de severidades y equipos del corpus."
}
```

**Feedbacks (scorers y juez):**
- `team_exact_match` = **no** — Equipo esperado Platform-SRE vs obtenido Backend-Core.
- `triage_rationale_quality` = **no** — La justificación es insuficiente y alucinada. Primero, el reporte original no menciona en ningún momento que el problema esté limitado al componente 'reporting-api', por lo que la justificación inventa una causa específica que no existe en el texto de entrada. Segundo, la justificación ignora la naturaleza del incidente (una falla en el controlador Ingress de Kubernetes, que es un componente de infraestructura) y lo asigna erróneamente a un equipo de desarrollo de producto (Backend-Core) en lugar del equipo de plataforma. Finalmente, la severidad P2 es cuestionable ante una pérdida de disponibilidad del 35% en un controlador de tráfico, lo cual suele ser P1.
- `severity_exact_match` = **no** — Severidad esperada P1 vs obtenida P2.
- `domain_contract_and_strategy` = **no** — Estrategia esperada langgraph_agent vs obtenida heuristic: la corrida del agente exige clasificación agéntica, no baseline heurístico.
