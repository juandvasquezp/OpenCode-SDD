"""Fixtures compartidas de las pruebas de aceptación de IncidentOps."""

import json
from pathlib import Path
from typing import Any, Dict, List

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from src.adapters.inbound.api.app import create_app
from src.adapters.inbound.cli import create_cli

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def sample_incidents() -> List[Dict[str, Any]]:
    """Carga el fixture canónico de 10 incidentes."""
    data_path = PROJECT_ROOT / "data" / "sample_incidents.json"
    return json.loads(data_path.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def raw_text_by_id(sample_incidents: List[Dict[str, Any]]) -> Dict[str, str]:
    """Indexa el texto crudo de cada incidente por su identificador."""
    return {item["id"]: item["raw_text"] for item in sample_incidents}


@pytest.fixture
def client() -> TestClient:
    """Cliente HTTP de la aplicación FastAPI recién creada."""
    return TestClient(create_app())


@pytest.fixture
def cli_app():
    """Aplicación Typer recién creada."""
    return create_cli()


@pytest.fixture
def cli_runner() -> CliRunner:
    """Ejecutor de comandos Typer/Click."""
    return CliRunner()
