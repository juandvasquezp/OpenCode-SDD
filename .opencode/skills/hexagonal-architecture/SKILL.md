---
name: hexagonal-architecture
description: Reglas de fronteras de la arquitectura hexagonal de IncidentOps (ADR-003). Úsalo para cualquier cambio que toque src/, añada imports, cree adaptadores o modifique puertos; define qué puede y qué no puede importar cada capa, la paridad entre adaptadores primarios y la validación estática con Ruff.
---

# Arquitectura Hexagonal en IncidentOps

Guía normativa de fronteras. La constitución del proyecto (`.specify/memory/constitution.md`,
Principios II y IV) hace vinculante ADR-003: las dependencias apuntan siempre hacia dentro y el
núcleo determinista (`src/domain/`) es el único dueño del comportamiento de negocio.

## Matriz de imports por capa

| Capa | Puede importar | No puede importar |
| :--- | :--- | :--- |
| `src/domain/` | Solo biblioteca estándar (`datetime`, `json`, `pathlib`) | Frameworks, HTTP, bases de datos, ORMs, `typer`, `fastapi`, `sqlite3`, `tiktoken`, cualquier capa externa |
| `src/application/` | Biblioteca estándar y `src.domain` | Frameworks, drivers de BD, adaptadores, cualquier librería externa |
| `src/adapters/inbound/` | `src.application` (y `src.domain` para sus tipos), su framework (FastAPI/Typer) | Drivers de BD, `sqlite3`, repositorios concretos importados directamente |
| `src/adapters/outbound/` | `src.application` (puertos), `src.domain`, `sqlite3` | Frameworks de transporte (FastAPI/Typer), reglas de negocio duplicadas |

Reglas operativas:

- `src/domain/` define entidades, objetos de valor y reglas puras. Cero imports de frameworks,
  HTTP, BD u ORMs; cero imports de capas externas del propio proyecto.
- `src/application/` expone los casos de uso (`IncidentService` en `services.py`) y declara los
  puertos con `typing.Protocol` en `ports.py`. Solo stdlib y `src.domain`.
- `src/adapters/inbound/` (REST con FastAPI, CLI con Typer, futuro MCP) delega **siempre** en
  `IncidentService`. Nunca importa drivers de BD ni repositorios concretos directamente: obtiene
  las implementaciones de los puertos a través de `src.adapters.outbound.factory`.
- `src/adapters/outbound/` implementa `IncidentRepositoryPort` (y los puertos que surjan); es la
  única capa que toca `sqlite3`. El adaptador activo se selecciona por configuración
  (`DATABASE_URL`); un motor nuevo exige ADR previo.
- Los esquemas de transporte (Pydantic, modelos de CLI) viven en el adaptador y se mapean a
  entidades de dominio; nunca cruzan hacia dentro.

## Paridad entre adaptadores primarios

- REST y CLI (y el futuro MCP) invocan **el mismo caso de uso** vía `IncidentService`; ninguno
  reimplementa triaje, SLA ni validación.
- El comportamiento observable es idéntico: mismas salidas para los mismos casos del fixture
  canónico (`data/sample_incidents.json`). Solo cambian serialización, códigos de salida y
  formato de error.
- `IncidentService` es el único punto de validación de entrada: HTTP traduce `ValidationError` a
  422 `application/problem+json`; la CLI a exit 1 con `error: <campo>: <mensaje>` en `stderr`.
  Ningún adaptador replica reglas de validación.
- Al añadir un adaptador primario nuevo, extiende la paridad: mismo contrato, mismas salidas,
  reutilizando el mismo servicio.

## Validación estática de fronteras con Ruff

Configuración objetivo (en `pyproject.toml`):

```toml
[tool.ruff]
src = ["src"]

[tool.ruff.lint]
select = ["E4", "E7", "E9", "F", "TID"]

[tool.ruff.lint.flake8-tidy-imports]
ban-relative-imports = "parents"
```

- `TID251` (banned-api) prohíbe módulos vetados por capa; `TID252` con
  `ban-relative-imports = "parents"` impide saltos de frontera con imports relativos ascendentes
  (`from ..domain ...`), forzando rutas absolutas visibles y auditables.
- Archivos jerárquicos `ruff.toml` afinan la regla por capa:
  - `src/domain/ruff.toml`: banea `fastapi`, `typer`, `sqlite3`, `tiktoken`, `src.adapters`,
    `src.application`.
  - `src/application/ruff.toml`: banea `fastapi`, `typer`, `sqlite3`, `tiktoken`,
    `src.adapters`.
  - `src/adapters/inbound/ruff.toml`: banea `sqlite3` y los módulos concretos de
    `src.adapters.outbound` (se accede solo vía `src.adapters.outbound.factory`).
- Comando obligatorio antes de dar un cambio por terminado:

  ```bash
  uv run ruff check src/
  ```

- Ruff es la puerta rápida; la prueba de arquitectura basada en `ast`
  (`tests/test_architecture.py`) es la verificación semántica complementaria. Ambas deben estar
  en verde.

## Referencias

- Constitución: `.specify/memory/constitution.md` (Principios II y IV).
- ADR-003: `docs/adr/003-arquitectura-hexagonal.md`.
- Prueba de arquitectura: `tests/test_architecture.py`.
- Guía operativa: `AGENTS.md`.
