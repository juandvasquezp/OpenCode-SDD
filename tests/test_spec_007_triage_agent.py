"""Pruebas de aceptación BDD del Hito 007 (triaje agéntico con respaldo determinista).

Recorren los escenarios de `specs/007-langgraph-triage-agent/spec.md` con dobles
de prueba 100% offline: un almacén semántico en memoria y un LLM falso
determinista inyectado por el parámetro `llm` del agente (mismo mecanismo que
el detector de duplicados de ADR-007). Ninguna prueba exige red, credenciales,
daemon Docker ni PostgreSQL.
"""

import asyncio
import json
from typing import Any, Dict, List, Optional

import pytest
from fastapi.testclient import TestClient
from mcp.server import MCPServer
from typer.testing import CliRunner

from src.adapters.inbound.api.app import create_app
from src.adapters.inbound.cli import create_cli
from src.adapters.inbound.mcp_server import create_mcp_server
from src.adapters.outbound.factory import create_incident_service
from src.adapters.outbound.langgraph_triage_agent import (
    STRATEGY_AGENT,
    STRATEGY_FALLBACK,
    STRATEGY_HEURISTIC,
    LangGraphTriageAgent,
    RuleBasedTriageClassifier,
    _TriageVerdict,
)
from src.application.ports import IncidentSemanticSearchPort, TriageClassifierPort
from src.application.services import IncidentService
from src.domain.models import SimilarIncidentMatch, TriageResult
from src.domain.triage_rules import classify_incident_report
from tests.conftest import PAYMENTS_OUTAGE_RAW_TEXT

TRIAGE_PATH = "/api/v1/incidents/triage"
CREATE_PATH = "/api/v1/incidents"

# Reporte parafraseado del escenario 1: caída total de cobros sin "502"
# ni "urgente" — el motor literal no lo clasifica, el agente sí.
PARAPHRASE_RAW_TEXT = (
    "El checkout no procesa ningún pago desde hace diez minutos: ningún "
    "cliente logra completar una compra y todos los comercios reportan "
    "reclamos de cobros fallidos."
)

PAYMENTS_VERDICT = _TriageVerdict(
    severity="P0",
    component="payments-gateway",
    recommended_team="Backend-Core",
    duplicate_group_key="payments-gateway:http-502-outage",
    rationale="Caída total del flujo de cobros: afecta a todos los comercios.",
)


def _match(incident_id: str, status: str = "RESOLVED") -> SimilarIncidentMatch:
    """Coincidencia semántica de control: incidente histórico del gateway."""
    return SimilarIncidentMatch(
        incident_id=incident_id,
        title="Caída del gateway de pagos",
        component="payments-gateway",
        status=status,
        similarity_score=0.93,
        snippet="El gateway de pagos devuelve HTTP 502 en todas las transacciones.",
    )


class RecordingSemanticStore(IncidentSemanticSearchPort):
    """Doble del almacén semántico: coincidencias configurables y llamada registrada."""

    def __init__(
        self,
        matches: Optional[List[SimilarIncidentMatch]] = None,
        error: Optional[Exception] = None,
    ) -> None:
        self.matches = list(matches or [])
        self.error = error
        self.calls: List[Dict[str, Any]] = []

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
        self.calls.append(
            {
                "query_text": query_text,
                "limit": limit,
                "only_open": only_open,
                "exclude_incident_id": exclude_incident_id,
                "min_similarity": min_similarity,
            }
        )
        if self.error is not None:
            raise self.error
        return list(self.matches[:limit])


class FakeStructuredLLM:
    """LLM falso determinista: veredicto fijo, error configurable, prompts registrados."""

    def __init__(
        self,
        verdict: Optional[_TriageVerdict] = None,
        error: Optional[Exception] = None,
    ) -> None:
        self.verdict = verdict or PAYMENTS_VERDICT
        self.error = error
        self.prompts: List[str] = []

    def with_structured_output(self, schema):
        """Simula la cadena estructurada del SDK."""
        return self

    def invoke(self, prompt: str) -> _TriageVerdict:
        self.prompts.append(prompt)
        if self.error is not None:
            raise self.error
        return self.verdict


class SpyClassifier(TriageClassifierPort):
    """Clasificador espía: registra invocaciones; no debe llamarse con entradas inválidas."""

    def __init__(self) -> None:
        self.calls: List[tuple] = []

    def classify(self, incident_id: str, raw_text: str) -> TriageResult:
        self.calls.append((incident_id, raw_text))
        return classify_incident_report("INC-1001", PAYMENTS_OUTAGE_RAW_TEXT)


def _call_mcp(server: MCPServer, tool: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    """Invoca una herramienta MCP y devuelve la carga JSON que vería el cliente."""
    result = asyncio.run(server.call_tool(tool, arguments))
    assert result.is_error is False, result.content
    return json.loads(result.content[0].text)


def _agent(
    store: Optional[RecordingSemanticStore] = None,
    llm: Optional[FakeStructuredLLM] = None,
) -> LangGraphTriageAgent:
    return LangGraphTriageAgent(semantic_store=store, llm=llm)


# --- US1: triaje agéntico de reporte parafraseado + rechazo de entradas vacías ---


def test_bdd_triaje_agentico_de_reporte_parafraseado() -> None:
    """Dado un reporte parafraseado de caída total de cobros sin palabras clave
    literales, cuando el sistema lo clasifica con el agente, entonces es crítico
    (P0), del componente de pagos y del equipo del núcleo de backend, con
    estrategia langgraph_agent visible en REST y CLI."""
    service = IncidentService(triage_classifier=_agent(llm=FakeStructuredLLM()))

    http_response = TestClient(create_app(service=service)).post(
        TRIAGE_PATH,
        json={"incident_id": "INC-3102", "raw_text": PARAPHRASE_RAW_TEXT},
    )
    assert http_response.status_code == 200
    http_body = http_response.json()
    assert http_body["severity"] == "P0"
    assert http_body["component"] == "payments-gateway"
    assert http_body["recommended_team"] == "Backend-Core"
    assert http_body["duplicate_group_key"] == "payments-gateway:http-502-outage"
    assert http_body["strategy"] == STRATEGY_AGENT
    assert http_body["similar_incident_ids"] == []

    cli_runner = CliRunner()
    cli_result = cli_runner.invoke(
        create_cli(service=service),
        ["triage", "--incident-id", "INC-3102", "--raw-text", PARAPHRASE_RAW_TEXT],
    )
    assert cli_result.exit_code == 0
    assert json.loads(cli_result.stdout) == http_body


def test_bdd_rechazo_de_entradas_vacias_antes_del_agente() -> None:
    """Dado un identificador o un texto vacío o de solo espacios, cuando se
    solicita la clasificación, entonces se rechaza con error de validación antes
    de invocar al clasificador o al almacenamiento."""
    spy = SpyClassifier()
    service = IncidentService(triage_classifier=spy)
    client = TestClient(create_app(service=service))
    cli_app = create_cli(service=service)
    cli_runner = CliRunner()

    http_response = client.post(
        TRIAGE_PATH, json={"incident_id": "   ", "raw_text": "un reporte"}
    )
    assert http_response.status_code == 422
    assert http_response.headers["content-type"].startswith("application/problem+json")

    cli_result = cli_runner.invoke(
        cli_app, ["triage", "--incident-id", "INC-1", "--raw-text", "   "]
    )
    assert cli_result.exit_code == 1
    assert "error: raw_text: no puede estar vacío" in cli_result.output

    create_response = client.post(
        CREATE_PATH, json={"title": "Título", "raw_text": "   "}
    )
    assert create_response.status_code == 422

    assert spy.calls == []


# --- US2: enriquecimiento con incidentes históricos similares ---


def test_bdd_enriquecimiento_con_incidentes_historicos_similares() -> None:
    """Dado incidentes previos similares en el índice semántico, cuando llega un
    reporte nuevo parecido, entonces la clasificación consulta esos antecedentes
    (abiertos y resueltos, máximo tres) y devuelve sus identificadores como
    referencia coherente con la clasificación."""
    store = RecordingSemanticStore(matches=[_match("INC-1001"), _match("INC-1006")])
    llm = FakeStructuredLLM()
    service = IncidentService(triage_classifier=_agent(store=store, llm=llm))

    result = service.triage_incident("INC-3102", PARAPHRASE_RAW_TEXT)

    assert result.similar_incident_ids == ("INC-1001", "INC-1006")
    assert result.component == "payments-gateway"
    assert result.recommended_team == "Backend-Core"
    assert result.duplicate_group_key == "payments-gateway:http-502-outage"
    assert result.strategy == STRATEGY_AGENT

    # La recuperación consulta el historial completo (abiertos y resueltos).
    assert len(store.calls) == 1
    assert store.calls[0]["only_open"] is False
    assert store.calls[0]["limit"] == 3
    assert store.calls[0]["min_similarity"] == 0.45

    # El prompt del modelo cita los antecedentes como referencia de contexto.
    assert "INC-1001" in llm.prompts[0]
    assert "INC-1006" in llm.prompts[0]

    # Máximo tres referencias aunque el historial devuelva más.
    store_big = RecordingSemanticStore(
        matches=[
            _match(f"INC-200{i}") for i in range(5)
        ]
    )
    service_big = IncidentService(
        triage_classifier=_agent(store=store_big, llm=FakeStructuredLLM())
    )
    result_big = service_big.triage_incident("INC-3102", PARAPHRASE_RAW_TEXT)
    assert result_big.similar_incident_ids == ("INC-2000", "INC-2001", "INC-2002")


def test_bdd_busqueda_vacia_o_fallida_no_aborta() -> None:
    """Dado un índice semántico vacío o una búsqueda que falla, cuando llega un
    reporte, entonces la clasificación continúa con el texto del reporte sin
    abortar y la lista de referencias viene vacía."""
    # Almacén que falla por cuota o red: el agente continúa y avisa por stderr.
    failing = RecordingSemanticStore(error=RuntimeError("cuota agotada"))
    service = IncidentService(triage_classifier=_agent(store=failing, llm=FakeStructuredLLM()))
    result = service.triage_incident("INC-3102", PARAPHRASE_RAW_TEXT)
    assert result.strategy == STRATEGY_AGENT
    assert result.similar_incident_ids == ()
    assert result.severity == "P0"

    # Almacén sin antecedentes: clasifica igualmente, sin referencias.
    empty = RecordingSemanticStore(matches=[])
    service_empty = IncidentService(
        triage_classifier=_agent(store=empty, llm=FakeStructuredLLM())
    )
    result_empty = service_empty.triage_incident("INC-3102", PARAPHRASE_RAW_TEXT)
    assert result_empty.strategy == STRATEGY_AGENT
    assert result_empty.similar_incident_ids == ()

    # Sin almacén semántico configurado: clasifica solo con el texto.
    service_none = IncidentService(triage_classifier=_agent(llm=FakeStructuredLLM()))
    result_none = service_none.triage_incident("INC-3102", PARAPHRASE_RAW_TEXT)
    assert result_none.strategy == STRATEGY_AGENT
    assert result_none.similar_incident_ids == ()


# --- US3: fallback determinista ante fallo o ausencia de credenciales ---


def test_bdd_fallback_ante_fallo_o_ausencia_de_credenciales(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Dado un proveedor de IA que falla, expira, responde fuera del vocabulario
    o no tiene credencial configurada, cuando se clasifica, entonces la
    clasificación degrada automáticamente al motor de reglas con resultado
    válido y estrategia heuristic_fallback, conservando las referencias
    consultadas y sin exponer el fallo al usuario."""
    # El reporte de control sí coincide con una regla: el fallback es válido.
    expected = classify_incident_report("INC-1001", PAYMENTS_OUTAGE_RAW_TEXT)

    # Error o timeout del modelo.
    service = IncidentService(
        triage_classifier=_agent(llm=FakeStructuredLLM(error=TimeoutError("expiró")))
    )
    result = service.triage_incident("INC-1001", PAYMENTS_OUTAGE_RAW_TEXT)
    assert result.strategy == STRATEGY_FALLBACK
    assert result.severity == expected.severity
    assert result.component == expected.component
    assert result.recommended_team == expected.recommended_team
    assert result.duplicate_group_key == expected.duplicate_group_key
    assert result.similar_incident_ids == ()

    # Salida del modelo fuera del vocabulario de equipos.
    invalid_team = _TriageVerdict(
        severity="P0",
        component="payments-gateway",
        recommended_team="Security",
        duplicate_group_key="payments-gateway:http-502-outage",
        rationale="Equipo inventado.",
    )
    service_invalid = IncidentService(
        triage_classifier=_agent(llm=FakeStructuredLLM(verdict=invalid_team))
    )
    result_invalid = service_invalid.triage_incident("INC-1001", PAYMENTS_OUTAGE_RAW_TEXT)
    assert result_invalid.strategy == STRATEGY_FALLBACK
    assert result_invalid.recommended_team == expected.recommended_team

    # Salida del modelo fuera del vocabulario de severidades.
    invalid_severity = _TriageVerdict(
        severity="P9",
        component="payments-gateway",
        recommended_team="Backend-Core",
        duplicate_group_key="payments-gateway:http-502-outage",
        rationale="Severidad inventada.",
    )
    service_severity = IncidentService(
        triage_classifier=_agent(llm=FakeStructuredLLM(verdict=invalid_severity))
    )
    result_severity = service_severity.triage_incident(
        "INC-1001", PAYMENTS_OUTAGE_RAW_TEXT
    )
    assert result_severity.strategy == STRATEGY_FALLBACK
    assert result_severity.severity == expected.severity

    # Sin GEMINI_API_KEY el modelo perezoso falla y el grafo degrada.
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    service_no_key = IncidentService(triage_classifier=_agent())
    result_no_key = service_no_key.triage_incident("INC-1001", PAYMENTS_OUTAGE_RAW_TEXT)
    assert result_no_key.strategy == STRATEGY_FALLBACK
    assert result_no_key.severity == expected.severity

    # Las referencias consultadas antes del fallo se conservan como evidencia.
    store = RecordingSemanticStore(matches=[_match("INC-1001")])
    service_evidence = IncidentService(
        triage_classifier=_agent(
            store=store, llm=FakeStructuredLLM(error=RuntimeError("sin cuota"))
        )
    )
    result_evidence = service_evidence.triage_incident(
        "INC-1001", PAYMENTS_OUTAGE_RAW_TEXT
    )
    assert result_evidence.strategy == STRATEGY_FALLBACK
    assert result_evidence.similar_incident_ids == ("INC-1001",)

    # El fallo del proveedor nunca es visible: HTTP responde 200 con fallback.
    http_response = TestClient(create_app(service=service)).post(
        TRIAGE_PATH,
        json={"incident_id": "INC-1001", "raw_text": PAYMENTS_OUTAGE_RAW_TEXT},
    )
    assert http_response.status_code == 200
    assert http_response.json()["strategy"] == STRATEGY_FALLBACK


# --- US4: paridad multi-adaptador (REST, CLI y MCP) ---


def test_bdd_paridad_multi_adaptador_rest_cli_mcp(repository) -> None:
    """Dado el mismo reporte clasificado con el agente, cuando se consulta por
    web, terminal o cliente LLM —triaje directo o registro completo—, entonces
    todos los canales exponen la estrategia aplicada y las referencias
    consultadas con paridad campo a campo."""
    store = RecordingSemanticStore(matches=[_match("INC-1001")])
    service = IncidentService(
        repository=repository,
        triage_classifier=_agent(store=store, llm=FakeStructuredLLM()),
    )
    client = TestClient(create_app(service=service))
    cli_app = create_cli(service=service)
    cli_runner = CliRunner()
    mcp_server = create_mcp_server(service=service)

    http_body = client.post(
        TRIAGE_PATH,
        json={"incident_id": "INC-3102", "raw_text": PARAPHRASE_RAW_TEXT},
    ).json()

    cli_result = cli_runner.invoke(
        cli_app, ["triage", "--incident-id", "INC-3102", "--raw-text", PARAPHRASE_RAW_TEXT]
    )
    assert cli_result.exit_code == 0
    cli_body = json.loads(cli_result.stdout)

    mcp_payload = _call_mcp(
        mcp_server,
        "triage_incident",
        {"incident_id": "INC-3102", "raw_text": PARAPHRASE_RAW_TEXT},
    )

    assert http_body == cli_body == mcp_payload
    assert http_body["strategy"] == STRATEGY_AGENT
    assert http_body["similar_incident_ids"] == ["INC-1001"]

    # Registro completo: la estrategia viaja como triage_strategy en todos.
    http_create = client.post(
        CREATE_PATH,
        json={
            "title": "Cobros caídos",
            "raw_text": PARAPHRASE_RAW_TEXT,
            "incident_id": "INC-7001",
        },
    ).json()
    cli_create = cli_runner.invoke(
        cli_app,
        [
            "create",
            "--title",
            "Cobros caídos",
            "--raw-text",
            PARAPHRASE_RAW_TEXT,
            "--incident-id",
            "INC-7002",
        ],
    )
    assert cli_create.exit_code == 0
    cli_create_body = json.loads(cli_create.stdout)
    mcp_create = _call_mcp(
        mcp_server,
        "create_incident",
        {
            "title": "Cobros caídos",
            "raw_text": PARAPHRASE_RAW_TEXT,
            "incident_id": "INC-7003",
        },
    )

    assert http_create["incident_id"] == "INC-7001"
    assert cli_create_body["incident_id"] == "INC-7002"
    assert mcp_create["incident_id"] == "INC-7003"
    for payload in (http_create, cli_create_body, mcp_create):
        assert payload["triage_strategy"] == STRATEGY_AGENT
        assert payload["similar_incident_ids"] == ["INC-1001"]
        assert payload["severity"] == "P0"
        assert payload["component"] == "payments-gateway"
        assert payload["recommended_team"] == "Backend-Core"


# --- Composición y clasificador de reglas (FR-010, RNF-004) ---


def test_factory_con_clave_compone_el_agente(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Dado un entorno con credencial de Gemini, cuando se compone el servicio,
    entonces el clasificador de triaje es el agente con grafo aunque no haya
    almacén vectorial, y el detector de duplicados conserva su composición."""
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    service = create_incident_service("sqlite:///:memory:")
    assert isinstance(service.triage_classifier, LangGraphTriageAgent)


def test_factory_sin_clave_compone_el_clasificador_de_reglas(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Dado un entorno sin credencial de Gemini, cuando se compone el servicio,
    entonces el clasificador de triaje es el de reglas y la clasificación
    reproduce exactamente el comportamiento previo con estrategia heuristic."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    service = create_incident_service("sqlite:///:memory:")
    assert isinstance(service.triage_classifier, RuleBasedTriageClassifier)

    result = service.triage_incident("INC-1001", PAYMENTS_OUTAGE_RAW_TEXT)
    expected = classify_incident_report("INC-1001", PAYMENTS_OUTAGE_RAW_TEXT)
    assert result.strategy == STRATEGY_HEURISTIC
    assert result.severity == expected.severity
    assert result.component == expected.component
    assert result.recommended_team == expected.recommended_team
    assert result.duplicate_group_key == expected.duplicate_group_key
    assert result.similar_incident_ids == ()


def test_rule_based_classifier_marca_la_estrategia_segun_modo() -> None:
    """El clasificador de reglas reporta heuristic como composición por defecto
    y heuristic_fallback cuando el agente degrada hacia él."""
    default = RuleBasedTriageClassifier()
    assert (
        default.classify("INC-1001", PAYMENTS_OUTAGE_RAW_TEXT).strategy
        == STRATEGY_HEURISTIC
    )

    fallback = RuleBasedTriageClassifier(fallback_mode=True)
    result = fallback.classify("INC-1001", PAYMENTS_OUTAGE_RAW_TEXT)
    assert result.strategy == STRATEGY_FALLBACK
    assert result.similar_incident_ids == ()
