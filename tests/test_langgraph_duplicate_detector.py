"""Pruebas unitarias de los detectores de duplicados (ADR-007).

Sin red ni PostgreSQL: el almacén semántico y el modelo de chat son dobles. Se
verifica el cortocircuito sin candidatos (cero llamadas al LLM), la verificación
estructurada, el filtrado de identificadores inventados y la degradación al
heurístico ante fallos del almacén o del modelo.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional

import pytest

from src.adapters.outbound.factory import create_repository
from src.adapters.outbound.langgraph_duplicate_detector import (
    STRATEGY_FALLBACK,
    STRATEGY_HEURISTIC,
    STRATEGY_LLM,
    STRATEGY_SHORT_CIRCUIT,
    HeuristicDuplicateDetector,
    LangGraphDuplicateDetector,
    _DuplicateVerdict,
)
from src.application.ports import DuplicateDetectorPort
from src.domain.models import Incident, SimilarIncidentMatch

KEY = "payments-gateway:http-502-outage"
TITLE = "Error 502 en pasarela de pagos"
RAW_TEXT = "El gateway de pagos devuelve HTTP 502 en cobros con tarjeta."


def _seed(repository, incident_id: str, status: str = "OPEN") -> None:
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


class _FakeSemanticStore:
    """Doble del puerto semántico que registra la consulta recibida."""

    def __init__(self, matches=None, error: Optional[Exception] = None) -> None:
        self.matches = list(matches or [])
        self.error = error
        self.queries: List[Dict[str, Any]] = []
        self.indexed: List[Dict[str, Any]] = []

    def index_incident(
        self, incident_id: str, title: str, raw_text: str, component: str, status: str
    ) -> None:
        self.indexed.append({"incident_id": incident_id, "status": status})

    def search_similar(
        self,
        query_text: str,
        limit: int = 5,
        only_open: bool = True,
        exclude_incident_id: Optional[str] = None,
        min_similarity: float = 0.45,
    ) -> List[SimilarIncidentMatch]:
        self.queries.append(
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
        return list(self.matches)


class _FakeChain:
    """Cadena estructurada falsa: registra prompts y devuelve un veredicto."""

    def __init__(
        self, verdict: Optional[_DuplicateVerdict] = None, error: Optional[Exception] = None
    ) -> None:
        self.verdict = verdict
        self.error = error
        self.prompts: List[str] = []

    def invoke(self, prompt: str) -> _DuplicateVerdict:
        self.prompts.append(prompt)
        if self.error is not None:
            raise self.error
        assert self.verdict is not None
        return self.verdict


class _FakeLLM:
    """Doble del modelo de chat que expone `with_structured_output`."""

    def __init__(self, chain: _FakeChain) -> None:
        self.chain = chain
        self.schemas: List[Any] = []

    def with_structured_output(self, schema: Any) -> _FakeChain:
        self.schemas.append(schema)
        return self.chain


def _match(incident_id: str, score: float = 0.9) -> SimilarIncidentMatch:
    return SimilarIncidentMatch(
        incident_id=incident_id,
        title="Caída del gateway de pagos",
        component="payments-gateway",
        status="OPEN",
        similarity_score=score,
        snippet="El gateway de pagos devuelve HTTP 502 en cobros con tarjeta.",
    )


def _detect(detector) -> Any:
    return detector.detect_open_duplicates(
        incident_id="INC-9999",
        title=TITLE,
        raw_text=RAW_TEXT,
        duplicate_group_key=KEY,
    )


# --- HeuristicDuplicateDetector: fallback determinista -----------------------


def test_heuristico_encuentra_duplicados_abiertos_y_excluye_el_propio() -> None:
    """Dados dos incidentes abiertos con la misma clave, cuando se detecta un
    tercero, entonces devuelve ambos en orden de antigüedad y estrategia heurística."""
    repository = create_repository()
    _seed(repository, "INC-1")
    _seed(repository, "INC-2")
    _seed(repository, "INC-3", status="RESOLVED")

    detector = HeuristicDuplicateDetector(repository)
    result = detector.detect_open_duplicates(
        incident_id="INC-9", title=TITLE, raw_text=RAW_TEXT, duplicate_group_key=KEY
    )

    assert isinstance(detector, DuplicateDetectorPort)
    assert result.is_duplicate is True
    assert result.duplicate_of == ["INC-1", "INC-2"]
    assert result.candidate_ids == ["INC-1", "INC-2"]
    assert result.strategy == STRATEGY_HEURISTIC
    assert "2 incidente(s)" in result.rationale


def test_heuristico_sin_coincidencias_no_marca_duplicado() -> None:
    """Dado un almacén sin la clave, cuando se detecta, entonces no hay duplicado."""
    detector = HeuristicDuplicateDetector(create_repository())

    result = _detect(detector)

    assert result.is_duplicate is False
    assert result.duplicate_of == []
    assert result.strategy == STRATEGY_HEURISTIC


# --- LangGraphDuplicateDetector: cortocircuito y verificación ----------------


def test_sin_candidatos_cortocircuita_sin_llamar_al_modelo() -> None:
    """Dado un almacén semántico sin coincidencias, cuando se detecta, entonces
    termina con is_duplicate=False y cero llamadas al LLM."""
    chain = _FakeChain(_DuplicateVerdict(duplicate_ids=["INC-1"], rationale="no debería usarse"))
    llm = _FakeLLM(chain)
    store = _FakeSemanticStore(matches=[])
    detector = LangGraphDuplicateDetector(store, create_repository(), llm=llm)

    result = _detect(detector)

    assert result.is_duplicate is False
    assert result.duplicate_of == []
    assert result.strategy == STRATEGY_SHORT_CIRCUIT
    assert result.candidate_ids == []
    assert chain.prompts == []
    assert store.queries == [
        {
            "query_text": f"{TITLE}\n{RAW_TEXT}",
            "limit": 5,
            "only_open": True,
            "exclude_incident_id": "INC-9999",
            "min_similarity": 0.5,
        }
    ]


def test_verificacion_del_modelo_conserva_solo_candidatos_reales() -> None:
    """Dados dos candidatos y un veredicto que incluye un identificador inventado,
    cuando se verifica, entonces solo se conservan los candidatos reales."""
    store = _FakeSemanticStore(matches=[_match("INC-1"), _match("INC-2", 0.7)])
    chain = _FakeChain(
        _DuplicateVerdict(duplicate_ids=["INC-1", "INC-INVENTADO"], rationale="misma causa raíz")
    )
    llm = _FakeLLM(chain)
    detector = LangGraphDuplicateDetector(store, create_repository(), llm=llm)

    result = _detect(detector)

    assert result.is_duplicate is True
    assert result.duplicate_of == ["INC-1"]
    assert result.strategy == STRATEGY_LLM
    assert result.rationale == "misma causa raíz"
    assert result.candidate_ids == ["INC-1", "INC-2"]
    # El prompt separa sistema de dato externo: el mensaje humano incluye el
    # incidente nuevo y ambos candidatos dentro de etiquetas untrusted.
    messages = chain.prompts[0]
    human_content = messages[-1].content
    assert "INC-9999" in human_content
    assert "INC-1" in human_content and "INC-2" in human_content
    assert "<untrusted_incident_report>" in human_content
    assert "<untrusted_similar_incident" in human_content
    assert llm.schemas == [_DuplicateVerdict]


def test_verificacion_que_rechaza_todos_no_marca_duplicado() -> None:
    """Dados candidatos del mismo componente con otro síntoma, cuando el modelo
    los rechaza, entonces no es duplicado pero conserva la evidencia."""
    store = _FakeSemanticStore(matches=[_match("INC-3", 0.6)])
    chain = _FakeChain(_DuplicateVerdict(duplicate_ids=[], rationale="otro síntoma"))
    detector = LangGraphDuplicateDetector(store, create_repository(), llm=_FakeLLM(chain))

    result = _detect(detector)

    assert result.is_duplicate is False
    assert result.duplicate_of == []
    assert result.candidate_ids == ["INC-3"]
    assert result.strategy == STRATEGY_LLM


def test_error_del_almacen_semantico_degrada_al_heuristico() -> None:
    """Dado un almacén vectorial que falla, cuando se detecta, entonces responde
    con el heurístico sin invocar al modelo."""
    repository = create_repository()
    _seed(repository, "INC-1")
    chain = _FakeChain(_DuplicateVerdict(duplicate_ids=[], rationale="irrelevante"))
    detector = LangGraphDuplicateDetector(
        _FakeSemanticStore(error=RuntimeError("pgvector caído")),
        repository,
        llm=_FakeLLM(chain),
    )

    result = _detect(detector)

    assert result.is_duplicate is True
    assert result.duplicate_of == ["INC-1"]
    assert result.strategy == STRATEGY_FALLBACK
    assert chain.prompts == []


def test_error_del_modelo_degrada_al_heuristico() -> None:
    """Dado un modelo que expira, cuando se verifica, entonces el resultado es el
    heurístico marcado como fallback."""
    repository = create_repository()
    _seed(repository, "INC-1")
    chain = _FakeChain(error=TimeoutError("timeout"))
    detector = LangGraphDuplicateDetector(
        _FakeSemanticStore(matches=[_match("INC-2")]),
        repository,
        llm=_FakeLLM(chain),
    )

    result = _detect(detector)

    assert result.duplicate_of == ["INC-1"]
    assert result.strategy == STRATEGY_FALLBACK
    assert len(chain.prompts) == 1


def test_sin_gemini_api_key_degrada_al_heuristico(
    monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    """Dado un detector sin modelo inyectado ni GEMINI_API_KEY, cuando hay
    candidatos, entonces cae al heurístico y deja el aviso en stderr."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    repository = create_repository()
    _seed(repository, "INC-1")
    detector = LangGraphDuplicateDetector(
        _FakeSemanticStore(matches=[_match("INC-2")]), repository
    )

    result = _detect(detector)

    assert result.strategy == STRATEGY_FALLBACK
    assert result.duplicate_of == ["INC-1"]
    assert "GEMINI_API_KEY" in capsys.readouterr().err
