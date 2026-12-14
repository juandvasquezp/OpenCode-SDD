"""Pruebas de aceptación BDD del adaptador primario MCP (SDK oficial v2).

Recorren los mismos casos de uso que REST y CLI a través de las herramientas
MCP, con `SQLiteIncidentRepository` en `:memory:` y dobles de prueba: ninguna
prueba exige daemon Docker, PostgreSQL ni un cliente LLM real. Cada escenario
invoca la herramienta por su nombre, igual que lo haría el cliente, y compara el
resultado con el del `IncidentService` inyectado para demostrar paridad.
"""

import asyncio
import json
import re
from dataclasses import asdict
from datetime import datetime
from typing import Any, Dict, List, Optional

import pytest
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from src.adapters.inbound.mcp_server import (
    UNTRUSTED_CONTENT_WARNING,
    create_mcp_server,
)
from src.adapters.outbound.factory import create_incident_service
from src.application.services import IncidentService
from src.domain.models import SimilarIncidentMatch
from tests.conftest import (
    ACCOUNT_LOCKOUT_RAW_TEXT,
    PAYMENTS_OUTAGE_RAW_TEXT,
    SUMMARY_REFERENCE_TIME,
    UnavailableIncidentRepository,
)

CREATED_AT = "2026-11-23T10:00:00"
AUTOGEN_ID_PATTERN = re.compile(r"^INC-[0-9A-F]{8}$")
DOCSTRING_SECTIONS = ("Funcionamiento:", "Args:", "Returns:", "Errors:")
EXPECTED_TOOLS = {
    "check_health",
    "create_incident",
    "evaluate_incident_sla",
    "get_active_incidents_summary",
    "get_incident_lifecycle",
    "search_similar_incidents",
    "triage_incident",
}


@pytest.fixture
def mcp_service(repository) -> IncidentService:
    """Caso de uso con repositorio SQLite `:memory:` aislado por prueba."""
    return IncidentService(repository=repository)


@pytest.fixture
def mcp_server(mcp_service: IncidentService) -> MCPServer:
    """Servidor MCP con el servicio del escenario inyectado."""
    return create_mcp_server(service=mcp_service)


@pytest.fixture
def unhealthy_mcp_server() -> MCPServer:
    """Servidor MCP sobre el doble que reporta el almacén no disponible."""
    service = IncidentService(repository=UnavailableIncidentRepository())
    return create_mcp_server(service=service)


class _StubSemanticStore:
    """Doble del almacén vectorial: devuelve las coincidencias prefijadas."""

    def __init__(self, matches: Optional[List[SimilarIncidentMatch]] = None) -> None:
        self.matches = list(matches or [])

    def index_incident(
        self, incident_id: str, title: str, raw_text: str, component: str, status: str
    ) -> None:
        return None

    def search_similar(
        self,
        query_text: str,
        limit: int = 5,
        only_open: bool = True,
        exclude_incident_id: Optional[str] = None,
        min_similarity: float = 0.45,
    ) -> List[SimilarIncidentMatch]:
        return list(self.matches)


@pytest.fixture
def semantic_service(repository) -> IncidentService:
    """Caso de uso con almacén semántico doble y una coincidencia de control."""
    store = _StubSemanticStore(
        matches=[
            SimilarIncidentMatch(
                incident_id="INC-1001",
                title="Caída del gateway de pagos",
                component="payments-gateway",
                status="OPEN",
                similarity_score=0.93,
                snippet="El gateway de pagos devuelve HTTP 502",
            )
        ]
    )
    return IncidentService(repository=repository, semantic_store=store)


@pytest.fixture
def semantic_mcp_server(semantic_service: IncidentService) -> MCPServer:
    """Servidor MCP con el almacén semántico doble inyectado."""
    return create_mcp_server(service=semantic_service)


def _call(
    server: MCPServer,
    tool: str,
    arguments: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Invoca una herramienta MCP y devuelve la carga JSON que vería el cliente."""
    result = asyncio.run(server.call_tool(tool, arguments or {}))
    assert result.is_error is False, result.content
    return json.loads(result.content[0].text)


# --- Triaje: solo lectura y paridad con el dominio (Principio I) ---


def test_bdd_mcp_triage_clasifica_igual_que_el_servicio(
    mcp_server: MCPServer, mcp_service: IncidentService
) -> None:
    """Dado un reporte canónico de caída de pagos, cuando se invoca
    triage_incident por MCP, entonces devuelve la misma clasificación que el
    caso de uso compartido y no persiste el incidente."""
    payload = _call(
        mcp_server,
        "triage_incident",
        {"incident_id": "INC-1001", "raw_text": PAYMENTS_OUTAGE_RAW_TEXT},
    )

    expected = asdict(
        mcp_service.triage_incident("INC-1001", PAYMENTS_OUTAGE_RAW_TEXT)
    )
    # H007: el dominio preserva la tupla; el transporte siempre expone lista.
    expected["similar_incident_ids"] = list(expected["similar_incident_ids"])
    assert payload == expected
    assert payload["severity"] == "P0"
    assert mcp_service.get_active_incidents_summary()["total_active"] == 0


def test_bdd_mcp_triage_rechaza_texto_vacio(mcp_server: MCPServer) -> None:
    """Dado un reporte vacío, cuando se invoca triage_incident, entonces el
    cliente recibe un ToolError con prefijo invalid_argument y el campo."""
    with pytest.raises(ToolError, match="invalid_argument: raw_text"):
        asyncio.run(
            mcp_server.call_tool(
                "triage_incident", {"incident_id": "INC-1001", "raw_text": "  "}
            )
        )


# --- Creación: persiste, autogenera identificador y avisa conflictos ---


def test_bdd_mcp_create_persiste_y_es_visible(
    mcp_server: MCPServer, mcp_service: IncidentService
) -> None:
    """Dado un incidente nuevo, cuando se invoca create_incident, entonces se
    persiste con estado OPEN y luego es consultable por get_incident_lifecycle."""
    created = _call(
        mcp_server,
        "create_incident",
        {
            "title": "Caída del gateway de pagos",
            "raw_text": PAYMENTS_OUTAGE_RAW_TEXT,
            "incident_id": "INC-MCP-1",
            "created_at": CREATED_AT,
        },
    )

    assert created["incident_id"] == "INC-MCP-1"
    assert created["status"] == "OPEN"
    assert created["severity"] == "P0"
    assert created["created_at"] == CREATED_AT
    assert created["is_duplicate"] is False
    assert created["duplicate_of"] == []
    assert mcp_service.get_incident_lifecycle("INC-MCP-1")["status"] == "OPEN"

    lifecycle = _call(
        mcp_server, "get_incident_lifecycle", {"incident_id": "INC-MCP-1"}
    )
    assert lifecycle["incident_id"] == "INC-MCP-1"
    assert lifecycle["resolved_at"] is None


def test_bdd_mcp_create_autogenera_identificador(mcp_server: MCPServer) -> None:
    """Dado un create_incident sin incident_id, cuando se invoca la herramienta,
    entonces el servidor autogenera un identificador INC-<HEX8>."""
    created = _call(
        mcp_server,
        "create_incident",
        {"title": "Bloqueo de cuenta", "raw_text": ACCOUNT_LOCKOUT_RAW_TEXT},
    )

    assert AUTOGEN_ID_PATTERN.match(created["incident_id"])


def test_bdd_mcp_create_conflicto_por_identificador(mcp_server: MCPServer) -> None:
    """Dado un incidente ya registrado, cuando se repite create_incident con el
    mismo incident_id, entonces el cliente recibe un ToolError conflict y el
    incidente existente no se modifica."""
    arguments = {
        "title": "Caída del gateway de pagos",
        "raw_text": PAYMENTS_OUTAGE_RAW_TEXT,
        "incident_id": "INC-MCP-2",
        "created_at": CREATED_AT,
    }
    _call(mcp_server, "create_incident", arguments)

    with pytest.raises(ToolError, match="conflict: incident_id"):
        asyncio.run(mcp_server.call_tool("create_incident", arguments))


# --- Resumen de activos: solo lectura y paridad ---


def test_bdd_mcp_summary_almacen_vacio(mcp_server: MCPServer) -> None:
    """Dado un almacén vacío, cuando se invoca get_active_incidents_summary,
    entonces devuelve ceros, una lista vacía y la advertencia de contenido
    no confiable (etiquetado de datos externos, Semana 5)."""
    payload = _call(mcp_server, "get_active_incidents_summary")

    assert payload["total_active"] == 0
    assert payload["breached_count"] == 0
    assert payload["incidents"] == []
    assert payload["untrusted_content_warning"].startswith("untrusted_content:")


def test_bdd_mcp_summary_paridad_con_el_servicio(
    mcp_server: MCPServer,
    mcp_service: IncidentService,
    seeded_repository,
) -> None:
    """Dado el almacén sembrado de control, cuando se resume por MCP con la misma
    referencia, entonces el resultado coincide con el del caso de uso compartido
    más la advertencia de contenido no confiable que añade la frontera MCP."""
    arguments = {"reference_time": SUMMARY_REFERENCE_TIME}

    payload = _call(mcp_server, "get_active_incidents_summary", arguments)

    expected = mcp_service.get_active_incidents_summary(
        reference_time=SUMMARY_REFERENCE_TIME
    )
    assert payload == {
        **expected,
        "untrusted_content_warning": UNTRUSTED_CONTENT_WARNING,
    }
    assert payload["total_active"] == 5
    assert payload["breached_count"] == 1


def test_bdd_mcp_summary_componente_vacio(mcp_server: MCPServer) -> None:
    """Dado un filtro de componente vacío, cuando se invoca el resumen, entonces
    el cliente recibe un ToolError invalid_argument sobre component."""
    with pytest.raises(ToolError, match="invalid_argument: component"):
        asyncio.run(
            mcp_server.call_tool(
                "get_active_incidents_summary", {"component": "   "}
            )
        )


# --- Auditoría de SLA: solo lectura, no encontrado y referencia inválida ---


def test_bdd_mcp_sla_inexistente(mcp_server: MCPServer) -> None:
    """Dado un identificador inexistente, cuando se audita el SLA por MCP,
    entonces el cliente recibe un ToolError not_found."""
    with pytest.raises(ToolError, match="not_found: incident_id"):
        asyncio.run(
            mcp_server.call_tool(
                "evaluate_incident_sla", {"incident_id": "INC-NO-EXISTE"}
            )
        )


def test_bdd_mcp_sla_referencia_anterior_a_la_creacion(mcp_server: MCPServer) -> None:
    """Dado un incidente creado a las 10:00, cuando se audita el SLA con una
    referencia anterior, entonces el cliente recibe invalid_argument."""
    _call(
        mcp_server,
        "create_incident",
        {
            "title": "Caída del gateway de pagos",
            "raw_text": PAYMENTS_OUTAGE_RAW_TEXT,
            "incident_id": "INC-MCP-3",
            "created_at": CREATED_AT,
        },
    )

    with pytest.raises(ToolError, match="invalid_argument: reference_time"):
        asyncio.run(
            mcp_server.call_tool(
                "evaluate_incident_sla",
                {
                    "incident_id": "INC-MCP-3",
                    "reference_time": "2026-11-23T09:00:00",
                },
            )
        )


def test_bdd_mcp_sla_paridad_con_el_servicio(
    mcp_server: MCPServer, mcp_service: IncidentService
) -> None:
    """Dado un incidente P0 creado a las 10:00, cuando se audita a las 12:00 por
    MCP, entonces coincide con el caso de uso y reporta 120 minutos consumidos."""
    _call(
        mcp_server,
        "create_incident",
        {
            "title": "Caída del gateway de pagos",
            "raw_text": PAYMENTS_OUTAGE_RAW_TEXT,
            "incident_id": "INC-MCP-4",
            "created_at": CREATED_AT,
        },
    )
    reference = "2026-11-23T12:00:00"

    payload = _call(
        mcp_server,
        "evaluate_incident_sla",
        {"incident_id": "INC-MCP-4", "reference_time": reference},
    )

    assert payload == mcp_service.evaluate_incident_sla("INC-MCP-4", reference)
    assert payload["elapsed_minutes"] == 120
    assert payload["is_breached"] is True
    assert payload["requires_escalation"] is True


# --- Ciclo de vida: consulta del estado registrado ---


def test_bdd_mcp_lifecycle_consulta_ciclo_de_vida(
    mcp_server: MCPServer, seed_incident
) -> None:
    """Dado un incidente registrado y resuelto, cuando se consulta su ciclo de
    vida por MCP, entonces devuelve estado, clasificación y marcas de tiempo."""
    seed_incident(
        incident_id="INC-MCP-5",
        title="Incidente resuelto de control",
        component="payments-gateway",
        severity="P0",
        status="RESOLVED",
        created_at=datetime(2026, 11, 23, 10, 0, 0),
        duplicate_group_key="payments-gateway:http-502-outage",
        recommended_team="Backend-Core",
        resolved_at=datetime(2026, 11, 23, 10, 30, 0),
    )

    payload = _call(
        mcp_server, "get_incident_lifecycle", {"incident_id": "INC-MCP-5"}
    )

    assert payload["status"] == "RESOLVED"
    assert payload["severity"] == "P0"
    assert payload["created_at"] == "2026-11-23T10:00:00"
    assert payload["resolved_at"] == "2026-11-23T10:30:00"


# --- Búsqueda semántica: similitud coseno y errores identificables ---


def test_bdd_mcp_search_similar_paridad_con_el_servicio(
    semantic_mcp_server: MCPServer, semantic_service: IncidentService
) -> None:
    """Dado un almacén con una coincidencia, cuando el cliente busca incidentes
    parecidos por MCP, entonces recibe el total y los mismos campos que el caso
    de uso compartido, con la similitud coseno y la advertencia de contenido
    no confiable por elemento (etiquetado de datos externos, Semana 5)."""
    payload = _call(
        semantic_mcp_server,
        "search_similar_incidents",
        {"query": "gateway de pagos 502", "limit": 3, "only_open": True},
    )

    expected = semantic_service.search_similar_incidents(
        "gateway de pagos 502", limit=3, only_open=True
    )
    assert payload == {
        "total": 1,
        "matches": [
            {**match, "untrusted_content_warning": UNTRUSTED_CONTENT_WARNING}
            for match in expected
        ],
    }
    match = payload["matches"][0]
    assert set(match) == {
        "incident_id",
        "title",
        "component",
        "status",
        "similarity_score",
        "snippet",
        "untrusted_content_warning",
    }
    assert match["similarity_score"] == 0.93


def test_bdd_mcp_search_similar_query_vacia(semantic_mcp_server: MCPServer) -> None:
    """Dada una consulta vacía, cuando el cliente busca por similitud, entonces
    recibe un error de validación identificable sobre query."""
    with pytest.raises(ToolError, match="invalid_argument: query"):
        asyncio.run(
            semantic_mcp_server.call_tool("search_similar_incidents", {"query": "  "})
        )


def test_bdd_mcp_search_similar_sin_almacen(mcp_server: MCPServer) -> None:
    """Dado un servidor sin almacén vectorial, cuando el cliente busca por
    similitud, entonces recibe un error de configuración identificable."""
    with pytest.raises(ToolError, match="configuration:"):
        asyncio.run(
            mcp_server.call_tool(
                "search_similar_incidents", {"query": "gateway de pagos"}
            )
        )


# --- Salud: diagnóstico sin excepción cuando el almacén no responde ---


def test_bdd_mcp_health_ok(mcp_server: MCPServer) -> None:
    """Dado un almacén accesible, cuando se invoca check_health por MCP, entonces
    devuelve {"status": "ok", "database": "connected"}."""
    payload = _call(mcp_server, "check_health")

    assert payload == {"status": "ok", "database": "connected"}


def test_bdd_mcp_health_no_disponible(unhealthy_mcp_server: MCPServer) -> None:
    """Dado un almacén que no responde, cuando se invoca check_health por MCP,
    entonces devuelve el diagnóstico de error sin lanzar excepción."""
    payload = _call(unhealthy_mcp_server, "check_health")

    assert payload == {"status": "error", "database": "unavailable"}


# --- Contrato de descubrimiento: docstrings y anotaciones para el LLM ---


def _tools(server: MCPServer) -> List[Any]:
    """Lista las herramientas publicadas por el servidor MCP."""
    return asyncio.run(server.list_tools())


def test_bdd_mcp_expone_las_siete_herramientas(mcp_server: MCPServer) -> None:
    """Dado el servidor MCP, cuando el cliente lista herramientas, entonces
    encuentra exactamente las siete capacidades comprometidas."""
    assert {tool.name for tool in _tools(mcp_server)} == EXPECTED_TOOLS


def test_bdd_mcp_docstrings_detallados(mcp_server: MCPServer) -> None:
    """Dado el servidor MCP, cuando el cliente inspecciona cada herramienta,
    entonces su descripción es multilínea y documenta funcionamiento, argumentos,
    salida y errores (material con el que el LLM decide cómo invocarla)."""
    for tool in _tools(mcp_server):
        description = tool.description or ""
        assert "\n" in description, f"{tool.name} tiene un docstring de una línea"
        for section in DOCSTRING_SECTIONS:
            assert section in description, f"{tool.name} no documenta {section}"


def test_bdd_mcp_anotaciones_solo_lectura(mcp_server: MCPServer) -> None:
    """Dado el servidor MCP, cuando el cliente inspecciona anotaciones, entonces
    create_incident no es de solo lectura y las consultas sí lo son."""
    annotations = {tool.name: tool.annotations for tool in _tools(mcp_server)}

    assert annotations["create_incident"].read_only_hint is False
    for name in EXPECTED_TOOLS - {"create_incident"}:
        assert annotations[name].read_only_hint is True


def test_bdd_mcp_no_escribe_en_stdout(mcp_server: MCPServer, capsys) -> None:
    """Dado el protocolo MCP sobre stdio, cuando se invoca una herramienta,
    entonces stdout queda vacío y el diagnóstico va exclusivamente a stderr."""
    _call(
        mcp_server,
        "triage_incident",
        {"incident_id": "INC-1001", "raw_text": PAYMENTS_OUTAGE_RAW_TEXT},
    )

    captured = capsys.readouterr()
    assert captured.out == ""


def test_bdd_mcp_factory_compone_el_servicio() -> None:
    """Dado un DATABASE_URL de memoria, cuando la fábrica compone el servicio,
    entonces el adaptador MCP usa ese repositorio y no otro."""
    service = create_incident_service("sqlite:///:memory:")

    assert isinstance(service, IncidentService)
    assert service.repository is not None
    assert service.check_health() is True
