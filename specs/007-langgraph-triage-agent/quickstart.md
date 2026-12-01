# Quickstart: Triaje agéntico con respaldo determinista (H007)

**Fecha**: 2026-12-01 | **Spec**: [spec.md](spec.md) | **Contratos**: [http.md](contracts/http.md) · [cli.md](contracts/cli.md) · [mcp.md](contracts/mcp.md)

Guía de validación runnable. La suite completa es 100% offline; los escenarios manuales con el
agente real requieren `GEMINI_API_KEY` y PostgreSQL vectorial (opcional para la referencia de
contexto).

## Prerrequisitos

```bash
uv sync                                   # entorno
uv run pytest -q                          # suite completa offline (debe estar en verde)
```

## 1. Determinismo por defecto (sin credencial)

```bash
uv run python -m src.adapters.inbound.cli triage --incident-id INC-1001 \
  --raw-text "URGENTE: El gateway de pagos devuelve HTTP 502 en todas las transacciones."
```

Esperado: una línea JSON con `"strategy":"heuristic"` y `"similar_incident_ids":[]` — el
clasificador de reglas compuesto por defecto; comportamiento previo intacto.

## 2. Respaldo determinista visible

```bash
GEMINI_API_KEY= uv run python -m src.adapters.inbound.cli triage --incident-id INC-3102 \
  --raw-text "El checkout no procesa ningún pago desde hace 10 minutos; los clientes ven error al pagar."
```

Esperado: con credencial ausente el agente no se compone (paso 1). Con credencial presente pero
proveedor caído, la misma llamada responde `"strategy":"heuristic_fallback"` con la clasificación
de las reglas — el triaje nunca deja de responder.

## 3. Paridad REST/CLI/MCP

```bash
uv run uvicorn src.adapters.inbound.api.app:app --host 127.0.0.1 --port 8000
curl -s -X POST localhost:8000/api/v1/incidents/triage \
  -H 'Content-Type: application/json' \
  -d '{"incident_id":"INC-3102","raw_text":"El checkout no procesa ningún pago."}'
```

Esperado: el mismo reporte produce la misma clasificación (severidad, componente, equipo, clave,
estrategia y referencias) por HTTP, CLI y MCP ([http.md](contracts/http.md),
[cli.md](contracts/cli.md), [mcp.md](contracts/mcp.md)).

## 4. Validación de entradas

```bash
uv run python -m src.adapters.inbound.cli triage --incident-id "  " --raw-text "x"
```

Esperado: `error: incident_id: no puede estar vacío` en `stderr` con exit 1 (HTTP: `422`;
MCP: `invalid_argument`), **antes** de invocar al agente o al almacenamiento.

## 5. Fronteras estáticas

```bash
uv run ruff check src/        # "All checks passed!" — cero langgraph/langchain_*/mcp en dominio y aplicación
uv run pytest -v              # incluye tests/test_architecture.py y tests/test_spec_007_triage_agent.py
```

Esperado: Ruff en verde, prueba de arquitectura en verde y los 5 escenarios BDD de
`tests/test_spec_007_triage_agent.py` pasando con dobles (sin red ni credenciales).
