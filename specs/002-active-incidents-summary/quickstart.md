# Quickstart: Resumen de incidentes activos (H002)

**Fecha**: 2026-11-23 | **Spec**: [spec.md](spec.md) | **Contratos**: [http.md](contracts/http.md), [cli.md](contracts/cli.md)

Guía de validación end-to-end de la capacidad. Los detalles de implementación viven en
`tasks.md` (fase siguiente); aquí solo se valida el comportamiento observable.

## Prerrequisitos

- Python ≥ 3.10 gestionado con `uv`.
- Entorno preparado con `uv sync` (único mecanismo de preparación; `nix develop` ya lo ejecuta).
- Sin datos previos: el repositorio por defecto es `sqlite:///:memory:` (vacío en cada
  ejecución), así que los escenarios con contenido usan las pruebas o siembran datos con el
  propio repositorio.

## 1. Suite completa (incluye los 4 escenarios BDD canónicos)

```bash
uv run pytest -v
```

**Esperado**: toda la suite en verde, incluyendo `tests/test_spec_002_summary.py` con los
escenarios de negocio (resumen global excluyendo `RESOLVED`, resumen filtrado por componente,
caso vacío con ceros, consulta equivalente por CLI) y la verificación de cumplimiento de
`IncidentRepositoryPort` sobre `SQLiteIncidentRepository`.

## 2. Verificación estática de fronteras

```bash
uv run ruff check src/
uv run pytest tests/test_architecture.py -v
```

**Esperado**: Ruff en verde con la configuración jerárquica (`TID251`/`TID252`) y la prueba de
arquitectura `ast` en verde, ahora cubriendo `src/adapters/outbound/`.

## 3. Validación manual por CLI

Estado vacío (repositorio en memoria sin datos):

```bash
uv run python -m src.adapters.inbound.cli summary
```

**Esperado**: exit 0 y una línea JSON en `stdout`:

```json
{"total_active":0,"breached_count":0,"incidents":[]}
```

Filtro inválido (validación del caso de uso):

```bash
uv run python -m src.adapters.inbound.cli summary --component "   "
```

**Esperado**: exit 1 y en `stderr` `error: component: no puede estar vacío`.

## 4. Validación manual por HTTP

Levantar el servidor:

```bash
uv run uvicorn src.adapters.inbound.api.app:app --host 127.0.0.1 --port 8000
```

Consultar (en otra terminal):

```bash
curl -s http://127.0.0.1:8000/api/v1/incidents/summary
curl -s "http://127.0.0.1:8000/api/v1/incidents/summary?component=payments-gateway"
curl -s "http://127.0.0.1:8000/api/v1/incidents/summary?component=payments-gateway&reference_time=2026-11-23T12:00:00"
```

**Esperado**: `200 OK` con `{"total_active":0,"breached_count":0,"incidents":[]}` sobre el
almacén vacío por defecto; con datos sembrados, totales consistentes con el detalle y el mismo
cuerpo que la CLI para los mismos parámetros (paridad, SC-002). Filtro vacío:

```bash
curl -s "http://127.0.0.1:8000/api/v1/incidents/summary?component=%20%20"
```

**Esperado**: `422` con `application/problem+json` identificando el campo `component`.

## 5. Criterios de aceptación verificables

- Solo `OPEN`, `IN_PROGRESS` y `ESCALATION_REQUIRED` aparecen; ningún `RESOLVED` (FR-002).
- Totales consistentes con el detalle en el 100 % de las consultas (SC-003).
- Estado vacío responde éxito con ceros, nunca error (FR del spec, caso vacío).
- Misma salida por HTTP y CLI para los mismos parámetros (SC-002).
- Resumen sobre 10.000 incidentes en menos de 2 segundos (SC-004).

## Cierre del cambio (Definition of Done de la constitución)

1. `uv run pytest` en verde.
2. `uv run ruff check src/` en verde.
3. Prueba de arquitectura en verde.
4. ADR-001 pasa a **Aceptado** (la optimización aterriza en el adaptador outbound; el legado
   queda congelado).
5. `AGENTS.md` documenta el subcomando `summary` y el endpoint.
6. `CONTEXT_LOG.md` re-medido con `uv run python -m src.context_audit` y sus tablas actualizadas
   (cambiaron `src/` y `docs/adr/`).
