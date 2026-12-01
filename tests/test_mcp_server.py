"""Pruebas unitarias del adaptador primario MCP.

Complementan la aceptación BDD: aquí se verifica el comportamiento propio del
adaptador (composición, serialización, traducción de errores y disciplina de
`stdout`/`stderr`) con un repositorio `sqlite:///:memory:` inyectado, sin cliente
LLM ni servicios externos.
"""

import asyncio
import json
from typing import Any, Dict, Optional
from unittest.mock import Mock

import pytest
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from typer.testing import CliRunner

from src.adapters.inbound.cli import create_cli
from src.adapters.inbound.mcp_server import create_mcp_server
from src.adapters.outbound.factory import create_repository
from src.application.services import (
    IncidentAlreadyExistsError,
    IncidentNotFoundError,
    IncidentService,
    RepositoryNotConfiguredError,
    ValidationError,
)
from tests.conftest import PAYMENTS_OUTAGE_RAW_TEXT

CREATED_AT = "2026-11-23T10:00:00"


class _FailingService(IncidentService):
    """Doble que falla en `check_health` con la excepción indicada."""

    def __init__(self, error: Exception) -> None:
        super().__init__(repository=None)
        self._error = error

    def check_health(self) -> bool:
        raise self._error


class _StubSemanticStore:
    """Doble del almacén vectorial para las pruebas del adaptador MCP."""

    def index_incident(
        self, incident_id: str, title: str, raw_text: str, component: str, status: str
    ) -> None:
        return None

    def search_similar(self, *args: Any, **kwargs: Any):
        return []


def _service() -> IncidentService:
    """Caso de uso con repositorio SQLite `:memory:` aislado por prueba."""
    return IncidentService(
        repository=create_repository("sqlite:///:memory:"),
        semantic_store=_StubSemanticStore(),
    )


def _call(
    server: MCPServer,
    tool: str,
    arguments: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Invoca una herramienta y devuelve la carga JSON que vería el cliente."""
    result = asyncio.run(server.call_tool(tool, arguments or {}))
    assert result.is_error is False, result.content
    return json.loads(result.content[0].text)


def test_servidor_reutiliza_el_servicio_inyectado() -> None:
    """Dado un servicio espía inyectado, cuando se invocan las siete herramientas,
    entonces cada una delega exactamente una vez en el caso de uso compartido."""
    spy = Mock(wraps=_service())
    server = create_mcp_server(service=spy)

    _call(
        server,
        "triage_incident",
        {"incident_id": "INC-1", "raw_text": PAYMENTS_OUTAGE_RAW_TEXT},
    )
    _call(
        server,
        "create_incident",
        {
            "title": "Caída del gateway de pagos",
            "raw_text": PAYMENTS_OUTAGE_RAW_TEXT,
            "incident_id": "INC-1",
            "created_at": CREATED_AT,
        },
    )
    _call(server, "get_active_incidents_summary")
    _call(
        server,
        "evaluate_incident_sla",
        {"incident_id": "INC-1", "reference_time": "2026-11-23T11:00:00"},
    )
    _call(server, "get_incident_lifecycle", {"incident_id": "INC-1"})
    _call(server, "search_similar_incidents", {"query": "gateway de pagos"})
    _call(server, "check_health")

    spy.triage_incident.assert_called_once()
    spy.create_incident.assert_called_once()
    spy.get_active_incidents_summary.assert_called_once()
    spy.evaluate_incident_sla.assert_called_once()
    spy.get_incident_lifecycle.assert_called_once()
    spy.search_similar_incidents.assert_called_once()
    spy.check_health.assert_called_once()


def test_serializacion_json_paridad_con_cli() -> None:
    """Dado el mismo almacén y el mismo reporte, cuando se clasifica por CLI y por
    MCP, entonces ambas interfaces producen el mismo JSON campo por campo."""
    service = _service()
    server = create_mcp_server(service=service)
    cli = create_cli(service=service)

    cli_result = CliRunner().invoke(
        cli,
        [
            "triage",
            "--incident-id",
            "INC-1001",
            "--raw-text",
            PAYMENTS_OUTAGE_RAW_TEXT,
        ],
    )
    payload = _call(
        server,
        "triage_incident",
        {"incident_id": "INC-1001", "raw_text": PAYMENTS_OUTAGE_RAW_TEXT},
    )

    assert cli_result.exit_code == 0
    assert json.loads(cli_result.stdout) == payload
    assert json.dumps(payload, ensure_ascii=False) == cli_result.stdout.strip()


@pytest.mark.parametrize(
    ("error", "prefix"),
    [
        (
            ValidationError("raw_text", "no puede estar vacío"),
            "invalid_argument: raw_text",
        ),
        (IncidentNotFoundError("INC-404"), "not_found: incident_id"),
        (IncidentAlreadyExistsError("INC-1"), "conflict: incident_id"),
        (
            RepositoryNotConfiguredError("sin repositorio"),
            "configuration: sin repositorio",
        ),
    ],
)
def test_traduccion_de_errores_a_tool_error(error: Exception, prefix: str) -> None:
    """Dada una falla anticipada del caso de uso, cuando la herramienta falla,
    entonces el cliente recibe un ToolError con el prefijo estable correspondiente."""
    server = create_mcp_server(service=_FailingService(error))

    with pytest.raises(ToolError) as excinfo:
        asyncio.run(server.call_tool("check_health", {}))

    assert prefix in str(excinfo.value)


def test_errores_no_escriben_en_stdout_y_dejan_rastro_en_stderr(capsys) -> None:
    """Dado un reporte vacío, cuando la clasificación falla, entonces stdout sigue
    vacío y el diagnóstico queda en stderr."""
    server = create_mcp_server(service=_service())

    with pytest.raises(ToolError):
        asyncio.run(
            server.call_tool(
                "triage_incident", {"incident_id": "INC-1", "raw_text": "  "}
            )
        )

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "incidentops.mcp: validación rechazada" in captured.err
