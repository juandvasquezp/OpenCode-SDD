"""Pruebas de aceptación BDD del chequeo de salud y el runtime dual (H004).

Mapean 1:1 los escenarios canónicos de specs/004-postgres-container-runtime/spec.md,
recorriendo los adaptadores primarios con TestClient (FastAPI) y CliRunner
(Typer), con almacenamiento SQLite `:memory:` y dobles de prueba (RNF-002):
ninguna prueba exige daemon Docker ni PostgreSQL levantado.
"""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.adapters.inbound.api.app import create_app
from src.adapters.outbound.factory import create_repository
from src.adapters.outbound.postgres_repository import PostgresIncidentRepository
from src.adapters.outbound.sqlite_repository import SQLiteIncidentRepository
from src.application.ports import IncidentRepositoryPort
from src.application.services import IncidentService
from tests.conftest import UnavailableIncidentRepository

HEALTH_PATH = "/health"
HEALTH_OK_BODY = {"status": "ok", "database": "connected"}
HEALTH_ERROR_BODY = {"status": "error", "database": "unavailable"}

PROJECT_ROOT = Path(__file__).resolve().parents[1]


# --- User Story 1: chequeo de salud de conectividad real (T007, T008) ---


def test_bdd_chequeo_salud_ok_sqlite_memory(health_client):
    """Dado el servicio con su almacén SQLite :memory: accesible, cuando se consulta
    GET /health, entonces responde 200 OK con {"status": "ok", "database":
    "connected"} y Content-Type application/json."""
    response = health_client.get(HEALTH_PATH)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == HEALTH_OK_BODY


def test_bdd_cli_health_ok(health_cli_app, cli_runner):
    """Dado el servicio con su almacén accesible, cuando se ejecuta el subcomando
    health, entonces termina exit 0 e imprime una línea JSON con {"status": "ok",
    "database": "connected"}."""
    result = cli_runner.invoke(health_cli_app, ["health"])

    assert result.exit_code == 0
    assert json.loads(result.stdout) == HEALTH_OK_BODY


# --- User Story 2: señal honesta ante fallo de conectividad (T012, T013) ---


def test_bdd_health_no_disponible_503(unhealthy_client):
    """Dado un adaptador de persistencia que reporta no-disponible, cuando se
    consulta GET /health, entonces responde 503 Service Unavailable con
    {"status": "error", "database": "unavailable"} en JSON plano."""
    response = unhealthy_client.get(HEALTH_PATH)

    assert response.status_code == 503
    assert response.headers["content-type"].startswith("application/json")
    assert "problem+json" not in response.headers["content-type"]
    assert response.json() == HEALTH_ERROR_BODY


def test_bdd_cli_health_fallo_exit_1(unhealthy_cli_app, cli_runner):
    """Dado un adaptador de persistencia que reporta no-disponible, cuando se
    ejecuta el subcomando health, entonces termina exit 1 imprimiendo
    {"status": "error", "database": "unavailable"} en stdout."""
    result = cli_runner.invoke(unhealthy_cli_app, ["health"])

    assert result.exit_code == 1
    assert json.loads(result.stdout) == HEALTH_ERROR_BODY


def test_bdd_chequeo_en_vivo_sin_cache():
    """Dado un doble que alterna disponible y no-disponible entre consultas,
    cuando se consulta GET /health dos veces, entonces la primera responde 200 y
    la segunda 503: la verificación es en vivo, sin caché."""
    service = IncidentService(
        repository=UnavailableIncidentRepository(health_results=[True, False])
    )
    client = TestClient(create_app(service=service))

    first = client.get(HEALTH_PATH)
    second = client.get(HEALTH_PATH)

    assert first.status_code == 200
    assert first.json() == HEALTH_OK_BODY
    assert second.status_code == 503
    assert second.json() == HEALTH_ERROR_BODY


# --- User Story 3: selección transparente del motor (T016, T017) ---


def test_bdd_seleccion_de_motor_por_database_url(monkeypatch):
    """Dado una DATABASE_URL con cada esquema soportado, cuando se crea el
    repositorio, entonces postgresql:// y postgres:// activan PostgreSQL,
    sqlite:///:memory: y la variable ausente activan SQLite, y un esquema
    desconocido falla con ValueError que incluye la URL."""
    monkeypatch.delenv("DATABASE_URL", raising=False)

    postgres_url = "postgresql://usuario:clave@localhost:5432/incidentops"
    assert isinstance(create_repository(postgres_url), PostgresIncidentRepository)
    assert isinstance(
        create_repository("postgres://usuario:clave@localhost:5432/incidentops"),
        PostgresIncidentRepository,
    )
    assert isinstance(create_repository("sqlite:///:memory:"), SQLiteIncidentRepository)
    assert isinstance(create_repository(), SQLiteIncidentRepository)

    with pytest.raises(ValueError, match="mysql://no-soportado"):
        create_repository("mysql://no-soportado")


def test_repositories_cumplen_puerto_sin_servidor():
    """Dado los dos adaptadores de salida, cuando se instancian sin servidor
    PostgreSQL levantado, entonces ambos cumplen IncidentRepositoryPort
    (Protocol runtime_checkable) gracias a la conexión diferida."""
    sqlite_repo = create_repository("sqlite:///:memory:")
    postgres_repo = PostgresIncidentRepository(
        "postgresql://incidentops:incidentops@localhost:5432/incidentops"
    )

    assert isinstance(sqlite_repo, IncidentRepositoryPort)
    assert isinstance(postgres_repo, IncidentRepositoryPort)


# --- User Story 4: paridad del chequeo entre web y terminal (T020) ---


def test_bdd_paridad_chequeo_web_terminal(
    health_client, health_cli_app, cli_runner, unhealthy_client, unhealthy_cli_app
):
    """Dado el mismo servicio inyectado en ambos adaptadores primarios, cuando se
    consulta el chequeo por HTTP y por CLI, entonces ambas interfaces producen
    el mismo cuerpo JSON campo por campo; solo cambia 503 frente a exit 1."""
    http_ok = health_client.get(HEALTH_PATH)
    cli_ok = cli_runner.invoke(health_cli_app, ["health"])
    assert http_ok.status_code == 200
    assert cli_ok.exit_code == 0
    assert http_ok.json() == json.loads(cli_ok.stdout) == HEALTH_OK_BODY

    http_error = unhealthy_client.get(HEALTH_PATH)
    cli_error = cli_runner.invoke(unhealthy_cli_app, ["health"])
    assert http_error.status_code == 503
    assert cli_error.exit_code == 1
    assert http_error.json() == json.loads(cli_error.stdout) == HEALTH_ERROR_BODY


# --- User Story 5: orquestación reproducible (T021, verificación estructural) ---


def test_bdd_imagen_reproducible_python_slim_con_uv():
    """Dado el repositorio con su imagen de contenedor, cuando se lee el
    Dockerfile, entonces se construye sobre python:3.12-slim con uv sync,
    expone el puerto 8000 y arranca uvicorn sobre la app HTTP."""
    content = (PROJECT_ROOT / "Dockerfile").read_text(encoding="utf-8")

    assert "python:3.12-slim" in content
    assert "uv sync" in content
    assert "EXPOSE 8000" in content
    assert "uvicorn" in content
    assert "src.adapters.inbound.api.app:app" in content


def test_bdd_dockerignore_excluye_artefactos_locales():
    """Dado el build de la imagen, cuando se lee el .dockerignore, entonces
    excluye los artefactos locales .venv, __pycache__, .git y *.db."""
    content = (PROJECT_ROOT / ".dockerignore").read_text(encoding="utf-8")

    for pattern in (".venv", "__pycache__", ".git", "*.db"):
        assert pattern in content, f".dockerignore debe excluir {pattern}"


def test_bdd_orquestacion_dos_servicios_con_healthchecks():
    """Dado la orquestación de dos servicios, cuando se lee el docker-compose.yml,
    entonces db usa la imagen de PostgreSQL con pgvector y pg_isready, con volumen
    persistente, y api depende de su salud, apunta DATABASE_URL a db, expone
    /health y mapea el puerto 8000."""
    content = (PROJECT_ROOT / "docker-compose.yml").read_text(encoding="utf-8")

    assert "pgvector/pgvector:pg16" in content
    assert "pg_isready" in content
    assert "volumes:" in content
    assert "service_healthy" in content
    assert "DATABASE_URL" in content
    assert "postgresql://incidentops:incidentops@db:5432/incidentops" in content
    assert "/health" in content
    assert "8000:8000" in content
