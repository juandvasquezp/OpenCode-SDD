# Quickstart: Ciclo de vida, duplicados y auditoría de SLA (H003)

**Fecha**: 2026-11-24 | **Spec**: [spec.md](spec.md) | **Contratos**: [http.md](contracts/http.md), [cli.md](contracts/cli.md)

Guía de validación end-to-end de la capacidad. Los detalles de implementación viven en
`tasks.md` (fase siguiente); aquí solo se valida el comportamiento observable.

## Prerrequisitos

- Python ≥ 3.10 gestionado con `uv`.
- Entorno preparado con `uv sync` (único mecanismo de preparación; `nix develop` ya lo ejecuta).
- Sin datos previos: el repositorio por defecto es `sqlite:///:memory:` (vacío en cada
  ejecución). Para validar durabilidad entre sesiones, usar
  `DATABASE_URL=sqlite:///tmp/incidentops-h003.db`.

## 1. Suite completa (incluye los 5 escenarios BDD canónicos)

```bash
uv run pytest -v
```

**Esperado**: toda la suite en verde, incluyendo `tests/test_spec_003_lifecycle_sla.py` con los
escenarios de negocio: creación `201` sin duplicados (`is_duplicate=false`, `duplicate_of=[]`),
detección de duplicado abierto ignorando `RESOLVED`, auditoría determinista P2
viernes→lunes (`120/480/360/false/false`), `404` por id inexistente y `422` por referencia
anterior a la creación, y operación equivalente por CLI con paridad cuerpo a cuerpo.

## 2. Verificación estática de fronteras

```bash
uv run ruff check src/
uv run pytest tests/test_architecture.py -v
```

**Esperado**: Ruff en verde con la configuración jerárquica (`TID251`/`TID252`) y la prueba de
arquitectura `ast` en verde: ningún import nuevo cruza fronteras.

## 3. Validación manual por CLI

Creación (identificador autogenerado):

```bash
uv run python -m src.adapters.inbound.cli create \
  --title "Caída total del gateway de pagos" \
  --raw-text "Errores HTTP 502 masivos en el gateway de pagos, pagos rechazados en toda la plataforma"
```

**Esperado**: exit 0 y una línea JSON con `incident_id` con formato `INC-<HEX8>`, clasificación
completa, `"is_duplicate":false` y `"duplicate_of":[]`.

Auditoría determinista (escenario canónico del spec):

```bash
uv run python -m src.adapters.inbound.cli sla --incident-id <id> \
  --reference-time 2026-11-09T09:00:00
```

**Esperado**: exit 0 y una línea JSON con la evaluación para la referencia dada; repetir el
comando produce exactamente la misma salida (SC-003).

Errores (validación del caso de uso):

```bash
uv run python -m src.adapters.inbound.cli create --title "   " --raw-text "texto"
uv run python -m src.adapters.inbound.cli sla --incident-id INC-INEXISTENTE
```

**Esperado**: exit 1 con `error: title: no puede estar vacío` y
`error: incident_id: no existe el incidente` en `stderr`.

## 4. Validación manual por HTTP

Levantar el servidor:

```bash
uv run uvicorn src.adapters.inbound.api.app:app --host 127.0.0.1 --port 8000
```

Crear y consultar (en otra terminal):

```bash
curl -s -X POST http://127.0.0.1:8000/api/v1/incidents \
  -H "Content-Type: application/json" \
  -d '{"title":"Caída total del gateway de pagos","raw_text":"Errores HTTP 502 masivos en el gateway de pagos"}'
curl -s http://127.0.0.1:8000/api/v1/incidents/<id>/sla?reference_time=2026-11-09T09:00:00
curl -s http://127.0.0.1:8000/api/v1/incidents/<id>
```

**Esperado**: `201 Created` con `is_duplicate`/`duplicate_of`; `200 OK` con la evaluación de SLA
para la referencia; `200 OK` con el ciclo de vida. Errores:

```bash
curl -s -X POST http://127.0.0.1:8000/api/v1/incidents \
  -H "Content-Type: application/json" -d '{"title":"","raw_text":"texto"}'
curl -s "http://127.0.0.1:8000/api/v1/incidents/<id>/sla?reference_time=2020-01-01T00:00:00"
curl -s http://127.0.0.1:8000/api/v1/incidents/INC-INEXISTENTE
```

**Esperado**: `422` `application/problem+json` con el campo `title`; `422` con el campo
`reference_time` (anterior a la creación); `404` `application/problem+json`.

## 5. Durabilidad entre sesiones (SC-001)

```bash
DATABASE_URL=sqlite:///tmp/incidentops-h003.db uv run python -m src.adapters.inbound.cli create \
  --title "Incidente persistente" --raw-text "Errores HTTP 502 masivos en el gateway de pagos"
DATABASE_URL=sqlite:///tmp/incidentops-h003.db uv run python -m src.adapters.inbound.cli show \
  --incident-id <id>
```

**Esperado**: el `show` de la segunda sesión encuentra el incidente creado por la primera con
sus datos intactos. Al terminar, borrar `/tmp/incidentops-h003.db`.

## 6. Criterios de aceptación verificables

- Toda creación responde con clasificación completa, `is_duplicate` y `duplicate_of` (FR-001).
- `duplicate_of` solo contiene equivalentes abiertos, ordenados del más antiguo al más reciente;
  ningún `RESOLVED` (FR-003/FR-004).
- Misma salida por HTTP y CLI para los mismos parámetros (SC-002/SC-003).
- Referencia anterior a la creación → `422`/exit 1, nunca minutos negativos (FR-008).
- Creación con id existente → `409`/exit 1, el existente queda intacto (FR-011).
- Ciclo operativo completo en menos de 1 minuto por interfaz (SC-004).

## Cierre del cambio (Definition of Done de la constitución)

1. `uv run pytest` en verde.
2. `uv run ruff check src/` en verde.
3. Prueba de arquitectura en verde.
4. `AGENTS.md` documenta los endpoints y subcomandos nuevos.
5. `CONTEXT_LOG.md` re-medido con `uv run python -m src.context_audit` y sus tablas actualizadas
   (cambió `src/`).
