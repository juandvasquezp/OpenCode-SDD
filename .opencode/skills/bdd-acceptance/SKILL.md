---
name: bdd-acceptance
description: Flujo BDD de IncidentOps: redacción de escenarios Given/When/Then estilo Dan North en spec.md con vocabulario de negocio y su mapeo 1:1 a pruebas test_bdd_* con TestClient (FastAPI) y CliRunner (Typer). Úsalo al especificar o implementar cualquier capacidad con criterios de aceptación.
---

# Aceptación BDD en IncidentOps

La constitución del proyecto (`.specify/memory/constitution.md`, Principio V) exige que cada
capacidad se especifique con escenarios `Given / When / Then` **antes** de implementarse, en
español y con lenguaje de negocio, y que `uv run pytest -v` esté en verde para dar el cambio por
terminado.

## 1. Redactar escenarios en spec.md (estilo Dan North)

- Parte de la plantilla Spec Kit (`.specify/templates/spec-template.md`): historias de usuario
  priorizadas (P1, P2, P3...), independientemente testeables, con sus escenarios de aceptación.
- Escribe cada escenario como **Given / When / Then** en español:
  - **Given**: el estado inicial observable del negocio.
  - **When**: la acción que ejecuta el actor (equipo de soporte, SRE, sistema de monitoreo).
  - **Then**: el resultado esperado en términos de negocio.
- Usa **vocabulario ubicuo de negocio**: "un incidente crítico de pagos", "el equipo recomendado",
  "se incumple el SLA", "se agrupa como duplicado". Nada de nombres de clases Python
  (`TriageResult`, `IncidentService`), tablas SQL (`sla_policies`), endpoints ni códigos HTTP
  dentro del escenario.
- Un escenario, un comportamiento. Sin conjunciones que escondan varios casos ("y entonces
  también..."); si hay dos resultados, son dos escenarios.
- Nombra los escenarios por su intención de negocio ("Caída crítica del gateway de pagos"), no
  por su mecánica ("POST a /triage devuelve 200").
- Incluye casos borde como escenarios de primera clase: entradas vacías, reportes ambiguos,
  umbrales de SLA.

Ejemplo:

```markdown
**Acceptance Scenarios**:

1. **Given** un reporte de caída total del gateway de pagos con errores HTTP 502,
   **When** el sistema lo clasifica,
   **Then** se considera crítico (P0), se asigna al equipo del núcleo de backend
   y se agrupa con las caídas del mismo componente.
```

## 2. Mapear cada escenario 1:1 a pruebas test_bdd_*

- Cada escenario de spec.md corresponde a **exactamente una** función de prueba en `tests/`,
  nombrada `test_bdd_<escenario>` (p. ej. `test_bdd_caida_critica_del_gateway_de_pagos`).
  - Convención vigente: `test_bdd_*` para todo escenario **nuevo**; los `test_escenario_*`
    existentes en `test_spec_001_triage.py` son legado y se conservan con su nombre.
- El docstring de la función reproduce el escenario en una línea:
  `"""Dado ..., cuando ..., entonces ..."""`.
- Ejecuta los adaptadores primarios con sus herramientas de prueba, nunca con HTTP/CLI real:
  - REST: `TestClient` de FastAPI con el fixture `client` (`create_app()`).
  - CLI: `CliRunner` de Typer con los fixtures `cli_app` (`create_cli()`) y `cli_runner`.
  - Los fixtures viven en `tests/conftest.py`; reutilízalos, no los dupliques.
- **Almacenamiento aislado**: toda prueba que toque persistencia usa `:memory:` o un directorio
  temporal (`tmp_path`); ninguna prueba depende de estado dejada por otra ni de archivos del
  proyecto.
- Cuando el escenario aplique a ambas interfaces, verifica la **paridad**: misma salida JSON por
  HTTP y por CLI para el mismo caso del fixture canónico
  (`data/sample_incidents.json`), comparando cuerpo a cuerpo.
- Aserciones sobre el contrato, no sobre detalles de implementación: campos esperados, severidad,
  equipo recomendado, `duplicate_group_key` y `rationale` no vacío.
- Termina con la suite completa en verde:

  ```bash
  uv run pytest -v
  ```

## Referencias

- Constitución: `.specify/memory/constitution.md` (Principio V y Definition of Done).
- Plantilla de especificación: `.specify/templates/spec-template.md`.
- Fixtures compartidas: `tests/conftest.py`.
- Ejemplo de paridad REST/CLI: `tests/test_spec_001_triage.py`.
