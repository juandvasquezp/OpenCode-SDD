"""Pruebas de aceptación BDD de la detección de duplicados semántica (H006, ADR-007).

Recorren los escenarios de `specs/006-duplicados-semanticos/spec.md` sin red, sin
PostgreSQL y sin modelo real: repositorio SQLite `:memory:`, almacén semántico y
detector dobles. Cada prueba compara el resultado con el contrato del caso de uso.
"""

from typing import Any, Dict, List, Optional

import pytest

from src.adapters.outbound.factory import create_incident_service
from src.adapters.outbound.langgraph_duplicate_detector import (
    STRATEGY_FALLBACK,
    HeuristicDuplicateDetector,
    LangGraphDuplicateDetector,
)
from src.adapters.outbound.pgvector_semantic_store import PgVectorIncidentSemanticStore
from src.application.ports import DuplicateDetectorPort
from src.application.services import (
    IncidentService,
    SemanticStoreNotConfiguredError,
    ValidationError,
)
from src.domain.models import DuplicateDetectionResult, SimilarIncidentMatch

KEY = "payments-gateway:http-502-outage"
TITLE = "Error 502 en pasarela de pagos"
RAW_TEXT = "El gateway de pagos devuelve HTTP 502 en cobros con tarjeta."


class _FakeSemanticStore:
    """Doble del almacén semántico: devuelve coincidencias y registra indexaciones."""

    def __init__(self, matches=None, search_error=None, index_error=None) -> None:
        self.matches = list(matches or [])
        self.search_error = search_error
        self.index_error = index_error
        self.indexed: List[Dict[str, Any]] = []

    def index_incident(
        self, incident_id: str, title: str, raw_text: str, component: str, status: str
    ) -> None:
        if self.index_error is not None:
            raise self.index_error
        self.indexed.append(
            {
                "incident_id": incident_id,
                "title": title,
                "raw_text": raw_text,
                "component": component,
                "status": status,
            }
        )

    def search_similar(
        self,
        query_text: str,
        limit: int = 5,
        only_open: bool = True,
        exclude_incident_id: Optional[str] = None,
        min_similarity: float = 0.45,
    ) -> List[SimilarIncidentMatch]:
        if self.search_error is not None:
            raise self.search_error
        return list(self.matches)


class _FixedDetector:
    """Doble del puerto que devuelve un veredicto fijo y registra la llamada."""

    def __init__(self, result: DuplicateDetectionResult) -> None:
        self.result = result
        self.calls: List[Dict[str, Any]] = []

    def detect_open_duplicates(
        self, incident_id: str, title: str, raw_text: str, duplicate_group_key: str
    ) -> DuplicateDetectionResult:
        self.calls.append(
            {
                "incident_id": incident_id,
                "title": title,
                "raw_text": raw_text,
                "duplicate_group_key": duplicate_group_key,
            }
        )
        return self.result


def _seed(repository, incident_id: str, status: str = "OPEN") -> None:
    from datetime import datetime

    from src.domain.models import Incident

    repository.save_incident(
        Incident(
            incident_id=incident_id,
            title="Caída del gateway de pagos",
            component="payments-gateway",
            severity="P0",
            status=status,
            created_at=datetime(2026, 11, 23, 10, 0, 0),
            recommended_team="Backend-Core",
            duplicate_group_key=KEY,
        )
    )


# --- US1: registro con detección de duplicados -------------------------------


def test_bdd_creacion_con_detector_inyectado_usa_su_veredicto(repository) -> None:
    """Dado un detector inyectado que confirma un duplicado, cuando se registra un
    incidente, entonces el aviso de duplicado viene del detector."""
    detector = _FixedDetector(
        DuplicateDetectionResult(
            is_duplicate=True,
            duplicate_of=["INC-7777"],
            strategy="semantic_llm_verification",
            rationale="misma causa raíz",
            candidate_ids=["INC-7777"],
        )
    )
    service = IncidentService(repository=repository, duplicate_detector=detector)

    payload = service.create_incident(
        title=TITLE, raw_text=RAW_TEXT, incident_id="INC-9999"
    )

    assert payload["is_duplicate"] is True
    assert payload["duplicate_of"] == ["INC-7777"]
    assert detector.calls == [
        {
            "incident_id": "INC-9999",
            "title": TITLE,
            "raw_text": RAW_TEXT,
            "duplicate_group_key": KEY,
        }
    ]
    # El payload conserva las claves históricas y suma las aditivas del triaje
    # agéntico (H007, ADR-008): paridad REST/CLI/MCP sin romper contratos previos.
    assert set(payload) == {
        "incident_id",
        "title",
        "component",
        "severity",
        "status",
        "recommended_team",
        "duplicate_group_key",
        "rationale",
        "consistency_ratio",
        "created_at",
        "is_duplicate",
        "duplicate_of",
        "triage_strategy",
        "similar_incident_ids",
    }


def test_bdd_creacion_sin_detector_conserva_el_comportamiento_anterior(repository) -> None:
    """Dado un servicio sin detector inyectado, cuando se registra un incidente con
    un equivalente abierto, entonces el aviso coincide con la clave determinista."""
    _seed(repository, "INC-1001")
    service = IncidentService(repository=repository)

    payload = service.create_incident(
        title=TITLE, raw_text=RAW_TEXT, incident_id="INC-9999"
    )

    assert payload["is_duplicate"] is True
    assert payload["duplicate_of"] == ["INC-1001"]
    assert payload["duplicate_group_key"] == KEY


def test_bdd_creacion_indexa_el_incidente_tras_persistirlo(repository) -> None:
    """Dado un almacén semántico configurado, cuando se registra un incidente,
    entonces se indexa con el título, el texto y la clasificación del incidente."""
    store = _FakeSemanticStore()
    service = IncidentService(repository=repository, semantic_store=store)

    payload = service.create_incident(
        title=TITLE, raw_text=RAW_TEXT, incident_id="INC-9999"
    )

    assert store.indexed == [
        {
            "incident_id": "INC-9999",
            "title": TITLE,
            "raw_text": RAW_TEXT,
            "component": payload["component"],
            "status": "OPEN",
        }
    ]


def test_bdd_fallo_de_indexacion_no_aborta_el_registro(
    repository, capsys
) -> None:
    """Dado un almacén semántico que falla por cuota, cuando se registra un
    incidente, entonces queda persistido y el aviso va a stderr."""
    store = _FakeSemanticStore(index_error=RuntimeError("cuota agotada"))
    service = IncidentService(repository=repository, semantic_store=store)

    payload = service.create_incident(
        title=TITLE, raw_text=RAW_TEXT, incident_id="INC-9999"
    )

    assert payload["incident_id"] == "INC-9999"
    assert service.get_incident_lifecycle("INC-9999")["status"] == "OPEN"
    assert "INC-9999" in capsys.readouterr().err


def test_bdd_creacion_con_grafo_degrada_si_falla_el_almacen(repository) -> None:
    """Dado el grafo configurado y un almacén vectorial caído, cuando se registra un
    incidente con equivalente abierto, entonces la decisión es el fallback heurístico."""
    _seed(repository, "INC-1001")
    detector = LangGraphDuplicateDetector(
        _FakeSemanticStore(search_error=RuntimeError("pgvector caído")), repository
    )
    service = IncidentService(
        repository=repository,
        semantic_store=_FakeSemanticStore(search_error=RuntimeError("pgvector caído")),
        duplicate_detector=detector,
    )

    payload = service.create_incident(
        title=TITLE, raw_text=RAW_TEXT, incident_id="INC-9999"
    )

    assert payload["is_duplicate"] is True
    assert payload["duplicate_of"] == ["INC-1001"]
    assert detector.detect_open_duplicates(
        "INC-1", TITLE, RAW_TEXT, KEY
    ).strategy == STRATEGY_FALLBACK


# --- US2: búsqueda por similitud en el caso de uso ---------------------------


def test_bdd_busqueda_semantica_devuelve_los_campos_del_contrato(repository) -> None:
    """Dado un almacén con una coincidencia, cuando se busca por similitud, entonces
    cada elemento expone identificador, título, componente, estado, similitud y fragmento."""
    store = _FakeSemanticStore(
        matches=[
            SimilarIncidentMatch(
                incident_id="INC-1001",
                title="Caída del gateway de pagos",
                component="payments-gateway",
                status="OPEN",
                similarity_score=0.91,
                snippet="El gateway devuelve HTTP 502",
            )
        ]
    )
    service = IncidentService(repository=repository, semantic_store=store)

    matches = service.search_similar_incidents("gateway 502", limit=3)

    assert matches == [
        {
            "incident_id": "INC-1001",
            "title": "Caída del gateway de pagos",
            "component": "payments-gateway",
            "status": "OPEN",
            "similarity_score": 0.91,
            "snippet": "El gateway devuelve HTTP 502",
        }
    ]


def test_bdd_busqueda_semantica_rechaza_query_vacia(repository) -> None:
    """Dada una consulta vacía o de solo espacios, cuando se busca, entonces falla
    con un error de validación sobre el campo query."""
    service = IncidentService(repository=repository, semantic_store=_FakeSemanticStore())

    with pytest.raises(ValidationError) as excinfo:
        service.search_similar_incidents("   ")

    assert excinfo.value.field == "query"


@pytest.mark.parametrize("limit", [0, -1, 26])
def test_bdd_busqueda_semantica_rechaza_limite_fuera_de_rango(
    repository, limit: int
) -> None:
    """Dado un límite menor que 1 o mayor que 25, cuando se busca, entonces falla
    con un error de validación sobre el campo limit."""
    service = IncidentService(repository=repository, semantic_store=_FakeSemanticStore())

    with pytest.raises(ValidationError) as excinfo:
        service.search_similar_incidents("gateway", limit=limit)

    assert excinfo.value.field == "limit"


def test_bdd_busqueda_semantica_sin_almacen_no_se_degrada(repository) -> None:
    """Dado un servicio sin almacén vectorial, cuando se busca, entonces falla de
    forma explícita en lugar de devolver una búsqueda textual."""
    service = IncidentService(repository=repository)

    with pytest.raises(SemanticStoreNotConfiguredError):
        service.search_similar_incidents("gateway")


# --- US3: composición por DATABASE_URL y credencial --------------------------


def test_bdd_factory_sqlite_compone_detector_heuristico(monkeypatch) -> None:
    """Dado DATABASE_URL SQLite, cuando se compone el servicio, entonces usa el
    detector heurístico y no habilita el almacén vectorial."""
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    monkeypatch.setenv("GEMINI_API_KEY", "clave-de-prueba")

    service = create_incident_service()

    assert isinstance(service.duplicate_detector, HeuristicDuplicateDetector)
    assert service.semantic_store is None


def test_bdd_factory_postgres_con_clave_compone_el_grafo(monkeypatch) -> None:
    """Dado PostgreSQL y GEMINI_API_KEY, cuando se compone el servicio, entonces
    conecta el almacén vectorial y el detector con LLM sin abrir conexión."""
    monkeypatch.setenv("DATABASE_URL", "postgresql://usuario:secreto@localhost:5432/db")
    monkeypatch.setenv("GEMINI_API_KEY", "clave-de-prueba")

    service = create_incident_service()

    assert isinstance(service.duplicate_detector, LangGraphDuplicateDetector)
    assert isinstance(service.semantic_store, PgVectorIncidentSemanticStore)
    assert service.repository is not None


def test_bdd_factory_postgres_sin_clave_compone_detector_heuristico(monkeypatch) -> None:
    """Dado PostgreSQL sin GEMINI_API_KEY, cuando se compone el servicio, entonces
    usa el detector heurístico y deja el almacén vectorial desactivado."""
    monkeypatch.setenv("DATABASE_URL", "postgresql://usuario:secreto@localhost:5432/db")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    service = create_incident_service()

    assert isinstance(service.duplicate_detector, HeuristicDuplicateDetector)
    assert not isinstance(service.duplicate_detector, LangGraphDuplicateDetector)
    assert isinstance(service.duplicate_detector, DuplicateDetectorPort)
    assert service.semantic_store is None


def test_bdd_detector_heuristico_sobre_repositorio_real(repository) -> None:
    """Dado el repositorio real y un equivalente abierto, cuando se detecta por
    clave, entonces el resultado coincide con la consulta directa del puerto."""
    _seed(repository, "INC-1001")
    detector = HeuristicDuplicateDetector(repository)

    result = detector.detect_open_duplicates("INC-9999", TITLE, RAW_TEXT, KEY)

    expected = repository.find_open_duplicates(KEY)
    assert result.duplicate_of == [incident.incident_id for incident in expected]
