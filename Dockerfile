# Imagen reproducible de IncidentOps: python:3.12-slim + uv (ADR-004, RNF-001).

# --- Etapa de build: dependencias resueltas por uv desde pyproject.toml/uv.lock ---
FROM python:3.12-slim AS build
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

# --- Etapa final: runtime mínimo con la app y el entorno resuelto ---
FROM python:3.12-slim
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY src/ ./src/
ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000
CMD ["uvicorn", "src.adapters.inbound.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
